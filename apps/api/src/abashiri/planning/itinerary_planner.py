from datetime import datetime, time, timedelta

from abashiri.domain.models import (
    ExcludedCandidate,
    Itinerary,
    ItineraryItem,
    Spot,
    TravelMode,
    TripRequest,
)


class ItineraryPlanner:
    def __init__(self, spots: list[Spot]) -> None:
        self._spots = spots

    def plan(self, request: TripRequest, preferred_spot_id: str | None = None) -> Itinerary:
        excluded: list[ExcludedCandidate] = []
        candidates: list[Spot] = []
        for spot in self._spots:
            reason = self._exclusion_reason(spot, request)
            if reason:
                excluded.append(
                    ExcludedCandidate(spot_id=spot.id, spot_name=spot.name, reason=reason)
                )
            else:
                candidates.append(spot)

        meal_candidates = [spot for spot in candidates if "food" in spot.categories]
        candidates = [spot for spot in candidates if "food" not in spot.categories]
        candidates.sort(
            key=lambda spot: (
                spot.id == (preferred_spot_id or request.preferred_spot_id),
                self._score(spot, request),
            ),
            reverse=True,
        )
        current_time = request.start_at
        total_cost = 0
        items: list[ItineraryItem] = []
        alternatives: list[ItineraryItem] = []
        meal_target = self._meal_target(request, current_time)
        meal_scheduled = False
        visits_on_day = 0
        for spot in candidates:
            if current_time.date() > request.end_at.date():
                self._add_alternative(alternatives, spot, request)
                continue
            daily_closing = min(
                request.end_at,
                datetime.combine(current_time.date(), time(18, 0), tzinfo=current_time.tzinfo),
            )
            if current_time >= daily_closing:
                current_time = datetime.combine(
                    current_time.date() + timedelta(days=1), time(9, 0), tzinfo=current_time.tzinfo
                )
                meal_target = self._meal_target(request, current_time)
                meal_scheduled = False
                visits_on_day = 0
            if visits_on_day >= 3:
                next_day = datetime.combine(
                    current_time.date() + timedelta(days=1), time(9, 0), tzinfo=current_time.tzinfo
                )
                if next_day > request.end_at:
                    self._add_alternative(alternatives, spot, request)
                    continue
                current_time = next_day
                meal_target = self._meal_target(request, current_time)
                meal_scheduled = False
                visits_on_day = 0
            if (
                meal_target is not None
                and not meal_scheduled
                and current_time < meal_target
                and current_time
                + timedelta(
                    minutes=self._travel_minutes(request.travel_modes) + spot.visit_minutes
                )
                > meal_target
            ):
                meal_item = self._schedule_meal(
                    meal_candidates, request, current_time, total_cost, meal_target, excluded
                )
                if meal_item is not None:
                    items.append(meal_item)
                    total_cost += meal_item.spot.price_yen
                    current_time = meal_item.end_at
                    meal_scheduled = True
            travel_minutes = self._travel_minutes(request.travel_modes)
            travel_minutes_by_mode = self._travel_minutes_by_mode()
            arrival = current_time + timedelta(minutes=travel_minutes)
            finish = arrival + timedelta(minutes=spot.visit_minutes)
            opening = datetime.combine(arrival.date(), spot.open_time, tzinfo=arrival.tzinfo)
            closing = datetime.combine(arrival.date(), spot.close_time, tzinfo=arrival.tzinfo)
            if arrival < opening:
                arrival = opening
                finish = arrival + timedelta(minutes=spot.visit_minutes)
            if finish > closing:
                excluded.append(self._excluded(spot, "営業時間内に見学を完了できません"))
                continue
            elif finish > daily_closing:
                next_day = datetime.combine(
                    current_time.date() + timedelta(days=1), time(9, 0), tzinfo=current_time.tzinfo
                )
                if next_day <= request.end_at:
                    current_time = next_day
                    meal_target = self._meal_target(request, current_time)
                    meal_scheduled = False
                    visits_on_day = 0
                    arrival = current_time + timedelta(minutes=travel_minutes)
                    finish = arrival + timedelta(minutes=spot.visit_minutes)
                    opening = datetime.combine(
                        arrival.date(), spot.open_time, tzinfo=arrival.tzinfo
                    )
                    closing = datetime.combine(
                        arrival.date(), spot.close_time, tzinfo=arrival.tzinfo
                    )
                    arrival = max(arrival, opening)
                    finish = arrival + timedelta(minutes=spot.visit_minutes)
                if finish > closing or finish > request.end_at:
                    excluded.append(self._excluded(spot, "終了時刻までに見学を完了できません"))
                    continue
            if finish > request.end_at:
                excluded.append(self._excluded(spot, "終了時刻までに戻れません"))
            elif (
                request.budget_yen is not None
                and total_cost + spot.price_yen > request.budget_yen
            ):
                excluded.append(self._excluded(spot, "予算を超えます"))
            else:
                items.append(
                    ItineraryItem(
                        spot=spot,
                        start_at=arrival,
                        end_at=finish,
                        travel_minutes=travel_minutes,
                        travel_minutes_by_mode=travel_minutes_by_mode,
                        kind="visit",
                        selection_reason=self._selection_reason(spot, request),
                    )
                )
                total_cost += spot.price_yen
                current_time = finish
                visits_on_day += 1

        if meal_target is not None and not meal_scheduled and len(items) < 3:
            meal_item = self._schedule_meal(
                meal_candidates, request, current_time, total_cost, meal_target, excluded
            )
            if meal_item is not None:
                items.append(meal_item)
                total_cost += meal_item.spot.price_yen
                meal_scheduled = True

        return Itinerary(
            items=items,
            alternatives=alternatives[:2],
            excluded=excluded,
            total_cost_yen=total_cost,
            summary="条件を満たす候補を、移動と滞在時間を含めて時刻順に並べました。",
            assumptions=[
                f"出発地は{request.departure_location}です。移動時間は道路状況を反映しない概算で、徒歩と車の両方を比較して表示します。",
                f"同行者は{self._party_summary(request)}です。年齢層に配慮して提案しています。",
                "営業時間と提供内容は出発前に公式情報で確認してください。",
                *(
                    ["食事時間帯ですが、予算・営業時間・食事制約に合うお店は見つかりませんでした。"]
                    if meal_target is not None and not meal_scheduled
                    else []
                ),
            ],
        )

    def _add_alternative(
        self, alternatives: list[ItineraryItem], spot: Spot, request: TripRequest
    ) -> None:
        if any(item.spot.id == spot.id for item in alternatives):
            return
        alternative = self._replacement_item(spot, request)
        if alternative is not None:
            alternatives.append(alternative)

    def _replacement_item(self, spot: Spot, request: TripRequest) -> ItineraryItem | None:
        travel_minutes = self._travel_minutes(request.travel_modes)
        arrival = request.start_at + timedelta(minutes=travel_minutes)
        opening = datetime.combine(arrival.date(), spot.open_time, tzinfo=arrival.tzinfo)
        closing = datetime.combine(arrival.date(), spot.close_time, tzinfo=arrival.tzinfo)
        arrival = max(arrival, opening)
        finish = arrival + timedelta(minutes=spot.visit_minutes)
        if (
            finish > closing
            or finish > request.end_at
            or (request.budget_yen is not None and spot.price_yen > request.budget_yen)
        ):
            return None
        return ItineraryItem(
            spot=spot,
            start_at=arrival,
            end_at=finish,
            travel_minutes=travel_minutes,
            travel_minutes_by_mode=self._travel_minutes_by_mode(),
            kind="visit",
            selection_reason="旅程の観光先と入れ替えても、営業時間・予算・移動時間の条件を満たします。",
        )

    def _schedule_meal(
        self,
        candidates: list[Spot],
        request: TripRequest,
        current_time: datetime,
        total_cost: int,
        target: datetime,
        excluded: list[ExcludedCandidate],
    ) -> ItineraryItem | None:
        for spot in candidates:
            if spot.meal_tags & request.avoided_meal_tags:
                continue
            travel_minutes = self._travel_minutes(request.travel_modes)
            arrival = max(current_time + timedelta(minutes=travel_minutes), target)
            opening = datetime.combine(arrival.date(), spot.open_time, tzinfo=arrival.tzinfo)
            closing = datetime.combine(arrival.date(), spot.close_time, tzinfo=arrival.tzinfo)
            arrival = max(arrival, opening)
            finish = arrival + timedelta(minutes=spot.visit_minutes)
            if target.hour < 15 and (arrival.time() >= time(15, 0) or finish.time() > time(15, 0)):
                if not any(candidate.spot_id == spot.id for candidate in excluded):
                    excluded.append(self._excluded(spot, "ランチ営業時間内に食事を完了できません"))
                continue
            if finish > closing:
                if not any(candidate.spot_id == spot.id for candidate in excluded):
                    excluded.append(self._excluded(spot, "営業時間内に食事を完了できません"))
                continue
            if (
                finish <= request.end_at
                and (
                    request.budget_yen is None
                    or total_cost + spot.price_yen <= request.budget_yen
                )
            ):
                return ItineraryItem(
                    spot=spot,
                    start_at=arrival,
                    end_at=finish,
                    travel_minutes=travel_minutes,
                    travel_minutes_by_mode=self._travel_minutes_by_mode(),
                    kind="meal",
                    selection_reason="食事時間を確保し、食事制約に合うお店として選びました。",
                )
        return None

    @staticmethod
    def _meal_target(request: TripRequest, current_time: datetime) -> datetime | None:
        lunch = current_time.replace(hour=12, minute=30, second=0, microsecond=0)
        dinner = current_time.replace(hour=17, minute=0, second=0, microsecond=0)
        if current_time <= lunch and request.end_at >= lunch + timedelta(minutes=60):
            return lunch
        if current_time <= dinner and request.end_at >= dinner + timedelta(minutes=60):
            return dinner
        return None

    @staticmethod
    def _excluded(spot: Spot, reason: str) -> ExcludedCandidate:
        return ExcludedCandidate(spot_id=spot.id, spot_name=spot.name, reason=reason)

    @staticmethod
    def _travel_minutes(modes: set[TravelMode]) -> int:
        if TravelMode.CAR in modes:
            return 12
        if TravelMode.TAXI in modes:
            return 15
        if TravelMode.TRANSIT in modes:
            return 25
        return 20

    @staticmethod
    def _travel_minutes_by_mode() -> dict[TravelMode, int]:
        return {
            TravelMode.WALK: 20,
            TravelMode.CAR: 12,
        }

    @staticmethod
    def _exclusion_reason(spot: Spot, request: TripRequest) -> str | None:
        if spot.id in request.visited_spot_ids:
            return "訪問済みのため除外しました"
        if spot.meal_tags & request.avoided_meal_tags:
            return "食事制約に合いません"
        if spot.available_months and not ItineraryPlanner._is_available_during_trip(spot, request):
            return "この時期は営業・見頃の対象外です"
        return None

    @staticmethod
    def _is_available_during_trip(spot: Spot, request: TripRequest) -> bool:
        trip_day = request.start_at.date()
        while trip_day <= request.end_at.date():
            if trip_day.month in spot.available_months:
                return True
            trip_day += timedelta(days=1)
        return False

    @staticmethod
    def _score(spot: Spot, request: TripRequest) -> int:
        score = 10 * len(spot.categories & request.interests)
        if request.profile.value == "first_visit" and {"view", "museum"} & spot.categories:
            score += 4
        if request.profile.value == "local" and "museum" not in spot.categories:
            score += 2
        if any(member.kind == "child" for member in request.party) and spot.indoor:
            score += 2
        if sum(member.count for member in request.party) > 1 and "activity" in spot.categories:
            score += 2
        return score

    @staticmethod
    def _selection_reason(spot: Spot, request: TripRequest) -> str:
        matched = spot.categories & request.interests
        if matched:
            return (
                f"希望の「{'・'.join(sorted(matched))}」に合い、"
                f"{ItineraryPlanner._party_summary(request)}で楽しみやすいため選びました。"
            )
        return (
            "営業時間、予算、移動時間と"
            f"{ItineraryPlanner._party_summary(request)}の条件を満たすため選びました。"
        )

    @staticmethod
    def _party_summary(request: TripRequest) -> str:
        return "・".join(
            (
                f"{member.age_range or ''}"
                f"{'大人' if member.kind == 'adult' else '子ども'}{member.count}人"
            )
            for member in request.party
        )