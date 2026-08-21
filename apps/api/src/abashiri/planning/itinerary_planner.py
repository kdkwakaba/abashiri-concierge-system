import re
from datetime import datetime, time, timedelta
from math import asin, ceil, cos, radians, sin, sqrt
from random import Random

from abashiri.domain.meal_preferences import matches_meal_terms
from abashiri.domain.models import (
    ExcludedCandidate,
    Itinerary,
    ItineraryItem,
    MealPeriod,
    Spot,
    TravelMode,
    TripRequest,
    WalkingLoad,
)
from abashiri.planning.policy import (
    ABASHIRI_STATION_COORDINATES,
    CAR_SPEED_KMH,
    DAILY_END_HOUR,
    DEFAULT_MEAL_PRICE_PER_PERSON_YEN,
    EXPERIENCE_INTEREST,
    IZAKAYA_MEAL_MINUTES,
    MAX_VISITS_PER_DAY,
    MINIMUM_VISIT_MINUTES,
    WALKING_SPEED_KMH,
)
from abashiri.providers.transit_timetable import TransitTimetableProvider


class ItineraryPlanner:
    _MIN_PARTIAL_NAME_MATCH = 2
    _DESSERT_KEYWORDS = (
        "スイーツ",
        "デザート",
        "ケーキ",
        "菓子",
        "パティスリー",
        "アイス",
        "ソフトクリーム",
        "ジェラート",
        "パフェ",
        "ドーナツ",
        "クレープ",
        "シュークリーム",
        "甘味",
        "プリン",
        "タルト",
        "チョコレート",
        "大福",
        "団子",
        "饅頭",
        "たい焼き",
        "かき氷",
        "dessert",
        "sweets",
        "ice cream",
        "patisserie",
        "confection",
    )
    _BAR_KEYWORDS = (
        "スナック",
        "パブ",
        "ラウンジ",
        "ビアホール",
        "カクテル",
        "酒場",
        "立ち飲み",
        "pub",
        "lounge",
    )
    _BAR_PATTERN = re.compile(r"バー(?!ガー|ベキュー|ボン)|\bbar\b", re.IGNORECASE)
    _THEME_PRIORITY = (
        "museum",
        "art",
        "history",
        "culture",
        "shopping",
        "flowers",
        "birds",
        "wetland",
        "lake",
        "coast",
        "photography",
        "view",
        "nature",
        "food",
    )

    def __init__(
        self, spots: list[Spot], transit_timetable: TransitTimetableProvider | None = None
    ) -> None:
        self._spots = spots
        self._transit_timetable = transit_timetable

    def find_spot_id_in_message(self, message: str) -> str | None:
        matches = self.find_spot_ids_in_message(message)
        return matches[0] if len(matches) == 1 else None

    def find_spot_ids_in_message(self, message: str) -> list[str]:
        """Match every spot the traveller named, allowing shortened names."""
        normalized_message = self._normalize_spot_text(message)
        names = [self._normalize_spot_text(spot.name) for spot in self._spots]
        matches: list[tuple[int, str]] = []
        for spot, name in zip(self._spots, names, strict=True):
            if not name:
                continue
            if name in normalized_message:
                matched = name
            else:
                matched = self._longest_common_substring(name, normalized_message)
                if len(matched) < min(self._MIN_PARTIAL_NAME_MATCH, len(name)):
                    continue
                if not name.startswith(matched) and not name.endswith(matched):
                    continue
            if sum(matched in candidate for candidate in names) > 1:
                continue
            matches.append((normalized_message.index(matched), spot.id))
        return [spot_id for _, spot_id in sorted(matches)]

    def is_meal_spot(self, spot_id: str) -> bool:
        return any(spot.id == spot_id and "food" in spot.categories for spot in self._spots)

    @staticmethod
    def _longest_common_substring(left: str, right: str) -> str:
        longest = ""
        lengths = [0] * (len(right) + 1)
        for left_index in range(1, len(left) + 1):
            previous = 0
            for right_index in range(1, len(right) + 1):
                current = lengths[right_index]
                if left[left_index - 1] == right[right_index - 1]:
                    lengths[right_index] = previous + 1
                    if lengths[right_index] > len(longest):
                        longest = left[left_index - lengths[right_index] : left_index]
                else:
                    lengths[right_index] = 0
                previous = current
        return longest

    def plan(
        self,
        request: TripRequest,
        preferred_spot_id: str | None = None,
        preserved_spot_ids: set[str] | None = None,
        allow_constrained_estimated_meal: bool = False,
        preserved_spot_order: list[str] | None = None,
        preserved_meal_spot_ids: dict[MealPeriod, str] | None = None,
    ) -> Itinerary:
        randomizer = Random(request.recommendation_seed)
        preferred_spot_ids = set(preserved_spot_ids or ())
        preserved_order = {
            spot_id: index
            for index, spot_id in enumerate(preserved_spot_order or [])
        }
        preserved_meals = dict(preserved_meal_spot_ids or {})
        selected_spot_id = preferred_spot_id or request.preferred_spot_id
        excluded: list[ExcludedCandidate] = []
        candidates: list[Spot] = []
        for spot in self._spots:
            reason = self._exclusion_reason(spot, request, set(preserved_meals.values()))
            if reason:
                excluded.append(
                    ExcludedCandidate(spot_id=spot.id, spot_name=spot.name, reason=reason)
                )
            else:
                candidates.append(spot)

        meal_candidates = [
            spot
            for spot in candidates
            if "food" in spot.categories and not self._is_dessert_shop(spot)
        ]
        candidates = [spot for spot in candidates if spot not in meal_candidates]
        randomizer.shuffle(candidates)
        randomizer.shuffle(meal_candidates)
        candidates.sort(
            key=lambda spot: (
                spot.id == selected_spot_id and spot.id not in preserved_order,
                spot.id == selected_spot_id or spot.id in preferred_spot_ids,
                -preserved_order.get(spot.id, len(preserved_order)),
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
        current_spot: Spot | None = None
        scheduled_themes: set[str] = set()
        for index, spot in enumerate(candidates):
            if self._theme(spot) in scheduled_themes and any(
                self._theme(remaining) not in scheduled_themes
                for remaining in candidates[index + 1 :]
            ):
                self._add_alternative(alternatives, spot, request)
                excluded.append(self._excluded(spot, "旅程内の他の候補と内容が重なります"))
                continue
            if current_time.date() > request.end_at.date():
                self._add_alternative(alternatives, spot, request)
                continue
            daily_closing = self._daily_end_at(current_time, request)
            if current_time >= daily_closing:
                current_time = datetime.combine(
                    current_time.date() + timedelta(days=1), time(9, 0), tzinfo=current_time.tzinfo
                )
                meal_target = self._meal_target(request, current_time)
                meal_scheduled = False
                visits_on_day = 0
            if visits_on_day >= MAX_VISITS_PER_DAY:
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
                    minutes=self._minimum_travel_minutes(current_spot, spot, request, current_time)
                    + self._visit_duration_minutes(spot)
                )
                > meal_target
            ):
                meal_item = self._schedule_meal_for_period(
                    meal_candidates,
                    request,
                    current_time,
                    total_cost,
                    meal_target,
                    excluded,
                    current_spot,
                    randomizer,
                    self._preferred_spot_for_meal(preferred_spot_id, request, meal_target),
                    meal_target.hour >= 15,
                    preserved_meals,
                )
                meal_item = meal_item or self._estimated_meal(
                    request, current_time, meal_target, allow_constrained_estimated_meal
                )
                if (
                    meal_item is not None
                    and self._fits_budget(total_cost, meal_item.spot, request)
                    and self._can_return_by(
                        (
                            meal_item.spot
                            if self._coordinates(meal_item.spot) is not None
                            else current_spot
                        ),
                        meal_item.end_at,
                        request,
                    )
                ):
                    items.append(meal_item)
                    total_cost += self._cost_for_spot(meal_item.spot, request)
                    current_time = meal_item.end_at
                    meal_scheduled = True
                    if self._coordinates(meal_item.spot) is not None:
                        current_spot = meal_item.spot
            travel = self._travel(current_spot, spot, request.travel_modes, current_time)
            if travel is None:
                excluded.append(
                    self._excluded(spot, self._travel_exclusion_reason(current_spot, spot))
                )
                continue
            travel_minutes, travel_minutes_by_mode = travel
            arrival = current_time + timedelta(minutes=travel_minutes)
            finish = arrival + timedelta(minutes=self._visit_duration_minutes(spot))
            opening = datetime.combine(arrival.date(), spot.open_time, tzinfo=arrival.tzinfo)
            closing = datetime.combine(arrival.date(), spot.close_time, tzinfo=arrival.tzinfo)
            if arrival < opening:
                arrival = opening
                finish = arrival + timedelta(minutes=self._visit_duration_minutes(spot))
            daily_closing = self._daily_end_at(arrival, request)
            if finish > closing or finish > daily_closing:
                next_day = datetime.combine(
                    current_time.date() + timedelta(days=1), time(9, 0), tzinfo=current_time.tzinfo
                )
                if next_day <= request.end_at:
                    current_time = next_day
                    meal_target = self._meal_target(request, current_time)
                    meal_scheduled = False
                    visits_on_day = 0
                    travel = self._travel(current_spot, spot, request.travel_modes, current_time)
                    if travel is None:
                        excluded.append(
                            self._excluded(spot, self._travel_exclusion_reason(current_spot, spot))
                        )
                        continue
                    travel_minutes, travel_minutes_by_mode = travel
                    arrival = current_time + timedelta(minutes=travel_minutes)
                    finish = arrival + timedelta(minutes=self._visit_duration_minutes(spot))
                    opening = datetime.combine(
                        arrival.date(), spot.open_time, tzinfo=arrival.tzinfo
                    )
                    closing = datetime.combine(
                        arrival.date(), spot.close_time, tzinfo=arrival.tzinfo
                    )
                    arrival = max(arrival, opening)
                    finish = arrival + timedelta(minutes=self._visit_duration_minutes(spot))
                if finish > closing or finish > self._daily_end_at(arrival, request):
                    excluded.append(self._excluded(spot, "終了時刻までに見学を完了できません"))
                    continue
            return_item = self._return_item(spot, finish, request)
            if finish > request.end_at:
                excluded.append(self._excluded(spot, "終了時刻までに戻れません"))
            elif finish.date() == request.end_at.date() and (
                return_item is None or return_item.end_at > request.end_at
            ):
                excluded.append(
                    self._excluded(spot, f"{request.return_location}への帰着時刻に間に合いません")
                )
            elif request.budget_yen is not None and not self._fits_budget(
                total_cost, spot, request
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
                total_cost += self._cost_for_spot(spot, request)
                current_time = finish
                current_spot = spot
                visits_on_day += 1
                scheduled_themes.add(self._theme(spot))

        if meal_target is not None and not meal_scheduled:
            meal_item = self._schedule_meal_for_period(
                meal_candidates,
                request,
                current_time,
                total_cost,
                meal_target,
                excluded,
                current_spot,
                randomizer,
                self._preferred_spot_for_meal(preferred_spot_id, request, meal_target),
                meal_target.hour >= 15,
                preserved_meals,
            )
            meal_item = meal_item or self._estimated_meal(
                request, current_time, meal_target, allow_constrained_estimated_meal
            )
            if (
                meal_item is not None
                and self._fits_budget(total_cost, meal_item.spot, request)
                and self._can_return_by(
                    (
                        meal_item.spot
                        if self._coordinates(meal_item.spot) is not None
                        else current_spot
                    ),
                    meal_item.end_at,
                    request,
                )
            ):
                items.append(meal_item)
                total_cost += self._cost_for_spot(meal_item.spot, request)
                current_time = meal_item.end_at
                meal_scheduled = True
                if self._coordinates(meal_item.spot) is not None:
                    current_spot = meal_item.spot

        dinner_target = None
        if (
            not request.requested_meal_periods
            or (
                MealPeriod.DINNER in request.requested_meal_periods
                and (meal_target is None or meal_target.hour < 15)
            )
        ):
            dinner_target = self._dinner_target(request, current_time)
        if dinner_target is not None:
            dinner_item = self._schedule_meal_for_period(
                meal_candidates,
                request,
                current_time,
                total_cost,
                dinner_target,
                excluded,
                current_spot,
                randomizer,
                self._preferred_spot_for_meal(preferred_spot_id, request, dinner_target),
                True,
                preserved_meals,
            )
            dinner_item = dinner_item or self._estimated_meal(
                request, current_time, dinner_target, allow_constrained_estimated_meal
            )
            if (
                dinner_item is not None
                and self._fits_budget(total_cost, dinner_item.spot, request)
                and self._can_return_by(
                    (
                        dinner_item.spot
                        if self._coordinates(dinner_item.spot) is not None
                        else current_spot
                    ),
                    dinner_item.end_at,
                    request,
                )
            ):
                items.append(dinner_item)
                total_cost += self._cost_for_spot(dinner_item.spot, request)
                current_time = dinner_item.end_at
                if self._coordinates(dinner_item.spot) is not None:
                    current_spot = dinner_item.spot

        if items:
            return_item = self._return_item(current_spot, current_time, request)
            if return_item is not None:
                items.append(return_item)

        return Itinerary(
            items=items,
            alternatives=alternatives[:2],
            excluded=excluded,
            total_cost_yen=total_cost,
            summary="条件を満たす候補を、移動と滞在時間を含めて時刻順に並べました。",
            assumptions=[
                f"出発地は{request.departure_location}、帰着地は{request.return_location}です。徒歩・車・タクシーの移動時間は距離から算出した概算です。公共交通機関は有効な公式GTFS時刻表で経路が確認できた区間だけを表示します。徒歩で1時間以上の区間は車または時刻表で確認できた公共交通機関を前提にしています。",
                f"同行者は{self._party_summary(request)}です。年齢層に配慮して提案しています。",
                "営業時間と提供内容は出発前に公式情報で確認してください。",
                *(
                    ["店舗未指定の食事は、1人あたり1,500円で見積もっています。"]
                    if any(item.spot.id == "estimated-meal" for item in items)
                    else []
                ),
                *(
                    ["食事時間帯ですが、予算・営業時間・食事制約に合うお店は見つかりませんでした。"]
                    if meal_target is not None and not meal_scheduled
                    else []
                ),
            ],
        )

    @classmethod
    def _theme(cls, spot: Spot) -> str:
        """Group spots that offer a similar experience so a plan does not repeat one."""
        for theme in cls._THEME_PRIORITY:
            if theme in spot.categories:
                return theme
        return spot.id

    def _add_alternative(
        self, alternatives: list[ItineraryItem], spot: Spot, request: TripRequest
    ) -> None:
        if any(item.spot.id == spot.id for item in alternatives):
            return
        alternative = self._replacement_item(spot, request)
        if alternative is not None:
            alternatives.append(alternative)

    def _replacement_item(self, spot: Spot, request: TripRequest) -> ItineraryItem | None:
        travel = self._travel(None, spot, request.travel_modes, request.start_at)
        if travel is None:
            return None
        travel_minutes, travel_minutes_by_mode = travel
        arrival = request.start_at + timedelta(minutes=travel_minutes)
        opening = datetime.combine(arrival.date(), spot.open_time, tzinfo=arrival.tzinfo)
        closing = datetime.combine(arrival.date(), spot.close_time, tzinfo=arrival.tzinfo)
        arrival = max(arrival, opening)
        finish = arrival + timedelta(minutes=self._visit_duration_minutes(spot))
        if (
            finish > closing
            or finish > request.end_at
            or not self._fits_budget(0, spot, request)
            or (
                finish.date() == request.end_at.date()
                and (
                    (return_item := self._return_item(spot, finish, request)) is None
                    or return_item.end_at > request.end_at
                )
            )
        ):
            return None
        return ItineraryItem(
            spot=spot,
            start_at=arrival,
            end_at=finish,
            travel_minutes=travel_minutes,
            travel_minutes_by_mode=travel_minutes_by_mode,
            kind="visit",
            selection_reason="旅程の観光先と入れ替えても、営業時間・予算・移動時間の条件を満たします。",
        )

    def _schedule_meal_for_period(
        self,
        candidates: list[Spot],
        request: TripRequest,
        current_time: datetime,
        total_cost: int,
        target: datetime,
        excluded: list[ExcludedCandidate],
        current_spot: Spot | None,
        randomizer: Random,
        preferred_spot_id: str | None,
        require_substantial_meal: bool,
        preserved_meals: dict[MealPeriod, str],
    ) -> ItineraryItem | None:
        pinned_spot_id = preserved_meals.get(self._meal_period_of(target))
        if preferred_spot_id is not None and any(
            spot.id == preferred_spot_id for spot in candidates
        ):
            pinned_spot_id = None
        if pinned_spot_id is not None:
            preserved_item = self._schedule_meal(
                candidates,
                request,
                current_time,
                total_cost,
                target,
                excluded,
                current_spot,
                randomizer,
                preferred_spot_id,
                require_substantial_meal,
                pinned_spot_id,
            )
            if preserved_item is not None:
                return preserved_item
        return self._schedule_meal(
            candidates,
            request,
            current_time,
            total_cost,
            target,
            excluded,
            current_spot,
            randomizer,
            preferred_spot_id,
            require_substantial_meal,
        )

    @staticmethod
    def _meal_period_of(target: datetime) -> MealPeriod:
        return MealPeriod.LUNCH if target.hour < 15 else MealPeriod.DINNER

    def _schedule_meal(
        self,
        candidates: list[Spot],
        request: TripRequest,
        current_time: datetime,
        total_cost: int,
        target: datetime,
        excluded: list[ExcludedCandidate],
        current_spot: Spot | None,
        randomizer: Random,
        preferred_spot_id: str | None = None,
        require_substantial_meal: bool = False,
        pinned_spot_id: str | None = None,
    ) -> ItineraryItem | None:
        shuffled_candidates = candidates.copy()
        randomizer.shuffle(shuffled_candidates)
        if pinned_spot_id is not None:
            shuffled_candidates = [
                spot for spot in shuffled_candidates if spot.id == pinned_spot_id
            ]
        shuffled_candidates.sort(key=lambda spot: spot.id == preferred_spot_id, reverse=True)
        for spot in shuffled_candidates:
            if pinned_spot_id is None:
                if self._is_dessert_shop(spot):
                    if not any(candidate.spot_id == spot.id for candidate in excluded):
                        excluded.append(self._excluded(spot, "食事ではなくデザート中心の店です"))
                    continue
                if target.hour < 15 and not self._serves_lunch(spot):
                    if not any(candidate.spot_id == spot.id for candidate in excluded):
                        excluded.append(self._excluded(spot, "ランチ営業を行っていません"))
                    continue
                if require_substantial_meal and not self._is_substantial_meal(spot):
                    if not any(candidate.spot_id == spot.id for candidate in excluded):
                        excluded.append(self._excluded(spot, "夕食向けの食事を提供していません"))
                    continue
                if spot.meal_tags & request.avoided_meal_tags:
                    continue
                if not request.required_meal_tags <= spot.meal_tags:
                    if not any(candidate.spot_id == spot.id for candidate in excluded):
                        excluded.append(self._excluded(spot, "希望する食事内容に合いません"))
                    continue
                if not self._matches_requested_meal_terms(spot, request.requested_meal_terms):
                    if not any(candidate.spot_id == spot.id for candidate in excluded):
                        excluded.append(self._excluded(spot, "希望する料理を提供していません"))
                    continue
            travel = self._travel(current_spot, spot, request.travel_modes, current_time)
            if travel is None:
                if not any(candidate.spot_id == spot.id for candidate in excluded):
                    excluded.append(
                        self._excluded(spot, self._travel_exclusion_reason(current_spot, spot))
                    )
                continue
            travel_minutes, travel_minutes_by_mode = travel
            arrival = max(current_time + timedelta(minutes=travel_minutes), target)
            opening = datetime.combine(arrival.date(), spot.open_time, tzinfo=arrival.tzinfo)
            closing = datetime.combine(arrival.date(), spot.close_time, tzinfo=arrival.tzinfo)
            arrival = max(arrival, opening)
            finish = arrival + timedelta(minutes=self._meal_duration_minutes(spot))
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
                    finish.date() != request.end_at.date()
                    or (
                        (return_item := self._return_item(spot, finish, request)) is not None
                        and return_item.end_at <= request.end_at
                    )
                )
                and (request.budget_yen is None or self._fits_budget(total_cost, spot, request))
            ):
                return ItineraryItem(
                    spot=spot,
                    start_at=arrival,
                    end_at=finish,
                    travel_minutes=travel_minutes,
                    travel_minutes_by_mode=travel_minutes_by_mode,
                    kind="meal",
                    selection_reason="食事時間を確保し、食事制約に合うお店として選びました。",
                )
        return None

    def _estimated_meal(
        self,
        request: TripRequest,
        current_time: datetime,
        target: datetime,
        allow_constrained_estimated_meal: bool = False,
    ) -> ItineraryItem | None:
        if (
            request.required_meal_tags
            or request.avoided_meal_tags
            or request.requested_meal_periods
        ) and not allow_constrained_estimated_meal:
            return None
        arrival = max(current_time, target)
        finish = arrival + timedelta(minutes=60)
        if finish > request.end_at:
            return None
        spot = Spot(
            id="estimated-meal",
            name="食事（店舗未指定）",
            description="条件に合う店舗は、現地で営業時間と提供内容を確認して選びます。",
            categories={"food"},
            open_time=time(0, 0),
            close_time=time(23, 59),
            visit_minutes=60,
            price_yen=DEFAULT_MEAL_PRICE_PER_PERSON_YEN,
            source={
                "name": "食事料金の概算",
                "url": "https://visit-abashiri.jp/",
                "retrieved_at": current_time,
                "needs_confirmation": True,
            },
        )
        return ItineraryItem(
            spot=spot,
            start_at=arrival,
            end_at=finish,
            travel_minutes=0,
            travel_minutes_by_mode={},
            kind="meal",
            selection_reason="条件に合う実店舗が未登録のため、確認前提の食事時間を確保しました。",
        )

    @classmethod
    def _meal_duration_minutes(cls, spot: Spot) -> int:
        attributes = {value.casefold() for value in spot.categories | spot.meal_tags}
        description = f"{spot.name} {spot.description}".casefold()
        if "居酒屋" in description or "izakaya" in description or "izakaya" in attributes:
            return max(spot.visit_minutes, IZAKAYA_MEAL_MINUTES)
        return spot.visit_minutes

    @staticmethod
    def _preferred_spot_for_meal(
        preferred_spot_id: str | None, request: TripRequest, target: datetime
    ) -> str | None:
        if preferred_spot_id is None or not request.requested_meal_periods:
            return preferred_spot_id
        target_period = MealPeriod.LUNCH if target.hour < 15 else MealPeriod.DINNER
        return preferred_spot_id if target_period in request.requested_meal_periods else None

    @classmethod
    def _visit_duration_minutes(cls, spot: Spot) -> int:
        return max(spot.visit_minutes, MINIMUM_VISIT_MINUTES)

    @staticmethod
    def _is_substantial_meal(spot: Spot) -> bool:
        attributes = {value.casefold() for value in spot.categories | spot.meal_tags}
        description = f"{spot.name} {spot.description}".casefold()
        light_meal_keywords = ("軽食", "パン", "ベーカリー", "bakery", "cafe", "カフェ")
        return not any(
            keyword in attributes or keyword in description for keyword in light_meal_keywords
        )

    @classmethod
    def _is_dessert_shop(cls, spot: Spot) -> bool:
        return any(
            keyword in text
            for text in cls._meal_classification_texts(spot)
            for keyword in cls._DESSERT_KEYWORDS
        )

    @classmethod
    def _serves_lunch(cls, spot: Spot) -> bool:
        texts = cls._meal_classification_texts(spot)
        if any(keyword in text for text in texts for keyword in cls._BAR_KEYWORDS):
            return False
        return not any(cls._BAR_PATTERN.search(text) for text in texts)

    @staticmethod
    def _meal_classification_texts(spot: Spot) -> tuple[str, ...]:
        attributes = spot.categories | spot.meal_tags
        return (spot.name.casefold(), *(value.casefold() for value in attributes))

    @staticmethod
    def _matches_requested_meal_terms(spot: Spot, terms: set[str]) -> bool:
        return matches_meal_terms(spot.name, spot.description, spot.meal_tags, terms)

    @staticmethod
    def _normalize_spot_text(value: str) -> str:
        return re.sub(r"[\s　]+", "", value).casefold()

    @staticmethod
    def _party_size(request: TripRequest) -> int:
        return sum(member.count for member in request.party)

    def _cost_for_spot(self, spot: Spot, request: TripRequest) -> int:
        return spot.price_yen * self._party_size(request)

    def _fits_budget(self, total_cost: int, spot: Spot, request: TripRequest) -> bool:
        return (
            request.budget_yen is None
            or total_cost + self._cost_for_spot(spot, request) <= request.budget_yen
        )

    @staticmethod
    def _meal_target(request: TripRequest, current_time: datetime) -> datetime | None:
        lunch = current_time.replace(hour=12, minute=30, second=0, microsecond=0)
        dinner = current_time.replace(hour=18, minute=0, second=0, microsecond=0)
        meal_periods = request.requested_meal_periods
        if (
            (not meal_periods or MealPeriod.LUNCH in meal_periods)
            and current_time <= lunch
            and request.end_at >= lunch + timedelta(minutes=60)
        ):
            return lunch
        if (
            (not meal_periods or MealPeriod.DINNER in meal_periods)
            and current_time <= dinner
            and request.end_at >= dinner + timedelta(minutes=60)
        ):
            return dinner
        return None

    @staticmethod
    def _dinner_target(request: TripRequest, current_time: datetime) -> datetime | None:
        dinner = current_time.replace(hour=18, minute=0, second=0, microsecond=0)
        target = max(current_time, dinner)
        if target <= dinner + timedelta(hours=3) and request.end_at >= target + timedelta(
            minutes=60
        ):
            return target
        return None

    def _daily_end_at(self, current_time: datetime, request: TripRequest) -> datetime:
        if current_time.date() == request.end_at.date():
            return request.end_at
        return datetime.combine(
            current_time.date(), time(DAILY_END_HOUR), tzinfo=current_time.tzinfo
        )

    @staticmethod
    def _excluded(spot: Spot, reason: str) -> ExcludedCandidate:
        return ExcludedCandidate(spot_id=spot.id, spot_name=spot.name, reason=reason)

    def _minimum_travel_minutes(
        self, origin: Spot | None, destination: Spot, request: TripRequest, departure_at: datetime
    ) -> int:
        travel = self._travel(origin, destination, request.travel_modes, departure_at)
        return travel[0] if travel is not None else 60

    def _travel(
        self, origin: Spot | None, destination: Spot, modes: set[TravelMode], departure_at: datetime
    ) -> tuple[int, dict[TravelMode, int]] | None:
        minutes_by_mode = self._travel_minutes_by_mode(origin, destination, departure_at)
        if not minutes_by_mode:
            return None
        permitted = {mode: minutes_by_mode[mode] for mode in modes if mode in minutes_by_mode}
        if permitted.get(TravelMode.WALK, 0) >= 60:
            permitted.pop(TravelMode.WALK)
        if not permitted:
            return None
        return min(permitted.values()), minutes_by_mode

    def _travel_minutes_by_mode(
        self, origin: Spot | None, destination: Spot, departure_at: datetime
    ) -> dict[TravelMode, int]:
        origin_coordinates = self._coordinates(origin) if origin else ABASHIRI_STATION_COORDINATES
        destination_coordinates = self._coordinates(destination)
        if origin_coordinates is None or destination_coordinates is None:
            return {}
        distance_km = self._road_distance_km(origin_coordinates, destination_coordinates)
        car_minutes = ceil(distance_km / CAR_SPEED_KMH * 60 + 5)
        minutes_by_mode = {
            TravelMode.WALK: ceil(distance_km / WALKING_SPEED_KMH * 60),
            TravelMode.CAR: car_minutes,
            TravelMode.TAXI: car_minutes + 3,
        }
        if self._transit_timetable is not None:
            transit_minutes = self._transit_timetable.travel_minutes(
                origin_coordinates, destination_coordinates, departure_at
            )
            if transit_minutes is not None:
                minutes_by_mode[TravelMode.TRANSIT] = transit_minutes
        return minutes_by_mode

    def _return_item(
        self, origin: Spot | None, departure_at: datetime, request: TripRequest
    ) -> ItineraryItem | None:
        station = Spot(
            id="return-abashiri-station",
            name=f"{request.return_location}へ戻る",
            description=f"{request.end_at.strftime('%H:%M')}までに{request.return_location}へ戻る移動です。",
            categories={"transport"},
            open_time=time(0, 0),
            close_time=time(23, 59),
            visit_minutes=1,
            price_yen=0,
            latitude=ABASHIRI_STATION_COORDINATES[0],
            longitude=ABASHIRI_STATION_COORDINATES[1],
            source={
                "name": "網走駅",
                "url": "https://www.jrhokkaido.co.jp/network/station/station.html#4500",
                "retrieved_at": request.start_at,
                "needs_confirmation": True,
            },
        )
        travel = self._travel(origin, station, request.travel_modes, departure_at)
        if travel is None:
            return None
        travel_minutes, travel_minutes_by_mode = travel
        arrival = departure_at + timedelta(minutes=travel_minutes)
        return ItineraryItem(
            spot=station,
            start_at=departure_at,
            end_at=arrival,
            travel_minutes=travel_minutes,
            travel_minutes_by_mode=travel_minutes_by_mode,
            kind="return",
            selection_reason=f"終了時刻までに{request.return_location}へ戻れるよう、復路を確保しました。",
        )

    def _can_return_by(
        self, origin: Spot | None, departure_at: datetime, request: TripRequest
    ) -> bool:
        if departure_at.date() != request.end_at.date():
            return True
        return_item = self._return_item(origin, departure_at, request)
        return return_item is not None and return_item.end_at <= request.end_at

    def _travel_exclusion_reason(self, origin: Spot | None, destination: Spot) -> str:
        origin_coordinates = self._coordinates(origin) if origin else ABASHIRI_STATION_COORDINATES
        if origin_coordinates is None or self._coordinates(destination) is None:
            return "位置情報を取得できないため、正確な移動時間を算出できません"
        return "徒歩では1時間以上かかり、利用可能な車・公共交通機関がありません"

    @staticmethod
    def _coordinates(spot: Spot) -> tuple[float, float] | None:
        if spot.latitude is None or spot.longitude is None:
            return None
        return spot.latitude, spot.longitude

    @staticmethod
    def _road_distance_km(origin: tuple[float, float], destination: tuple[float, float]) -> float:
        origin_latitude, origin_longitude = map(radians, origin)
        destination_latitude, destination_longitude = map(radians, destination)
        latitude_delta = destination_latitude - origin_latitude
        longitude_delta = destination_longitude - origin_longitude
        haversine = (
            sin(latitude_delta / 2) ** 2
            + cos(origin_latitude) * cos(destination_latitude) * sin(longitude_delta / 2) ** 2
        )
        return 1.25 * 6371 * 2 * asin(sqrt(haversine))

    @staticmethod
    def _exclusion_reason(
        spot: Spot, request: TripRequest, exempt_meal_spot_ids: set[str] | None = None
    ) -> str | None:
        if spot.id in request.visited_spot_ids:
            return "訪問済みのため除外しました"
        if spot.id in request.excluded_spot_ids:
            return "旅程から外すご希望がありました"
        if "activity" in spot.categories and EXPERIENCE_INTEREST not in request.interests:
            return "体験を希望された場合にご提案します"
        if spot.id in (exempt_meal_spot_ids or set()):
            return None
        if spot.meal_tags & request.avoided_meal_tags:
            return "食事制約に合いません"
        if "food" in spot.categories and not request.required_meal_tags <= spot.meal_tags:
            return "希望する食事内容に合いません"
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
        if request.prefer_indoor and spot.indoor:
            score += 4
        if request.walking_load == WalkingLoad.SHORT:
            if spot.indoor:
                score += 2
            if spot.visit_minutes <= 60:
                score += 2
        return score

    @staticmethod
    def _selection_reason(spot: Spot, request: TripRequest) -> str:
        matched = spot.categories & request.interests
        preferences = []
        if request.prefer_indoor and spot.indoor:
            preferences.append("屋内で過ごしやすい")
        if request.walking_load == WalkingLoad.SHORT and (spot.indoor or spot.visit_minutes <= 60):
            preferences.append("移動と滞在の負担を抑えやすい")
        preference_text = f"{'・'.join(preferences)}ため、" if preferences else ""
        if matched:
            return (
                f"希望の「{'・'.join(sorted(matched))}」に合い、{preference_text}"
                f"{ItineraryPlanner._party_summary(request)}で楽しみやすいため選びました。"
            )
        return (
            f"{preference_text}営業時間、予算、移動時間と"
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
