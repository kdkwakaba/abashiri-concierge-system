import re
from calendar import monthrange
from datetime import timedelta

from abashiri.agents.concierge import Concierge, ExtractedConditions
from abashiri.domain.models import (
    Itinerary,
    MealPeriod,
    ReplanningDiff,
    ReplanRequest,
    ReplanResponse,
    TripRequest,
)
from abashiri.orchestration.review_coordinator import ReviewCoordinator
from abashiri.orchestration.router import RecommendationRouter
from abashiri.planning.itinerary_planner import ItineraryPlanner
from abashiri.planning.validator import ConstraintValidator


class Replanner:
    _CHANGE_INTENT = re.compile(r"変更|変え|替え|やめ|止め|外し|抜い|別の|違う|いらない|不要")
    _MEAL_TERM_TAGS = {
        "海鮮": {"seafood"},
        "寿司": {"seafood"},
        "焼肉": {"meat"},
        "ステーキ": {"meat"},
        "ジンギスカン": {"meat"},
    }

    @classmethod
    def _meal_term_tags(cls, term: str) -> set[str]:
        return cls._MEAL_TERM_TAGS.get(term, set())

    def __init__(
        self,
        planner: ItineraryPlanner,
        router: RecommendationRouter | None = None,
        validator: ConstraintValidator | None = None,
        review_coordinator: ReviewCoordinator | None = None,
    ) -> None:
        self._planner = planner
        self._router = router or RecommendationRouter()
        self._validator = validator or ConstraintValidator()
        self._review_coordinator = review_coordinator or ReviewCoordinator(planner, self._router)

    def replan(self, replan_request: ReplanRequest) -> ReplanResponse:
        old_plan = replan_request.previous_itinerary or self._planner.plan(replan_request.request)
        recommendations = self._router.select(replan_request.update_message)
        extracted = Concierge().extract(replan_request.update_message)
        request = self._apply_extracted_conditions(
            replan_request.request, replan_request.update_message, extracted
        )
        avoid_tags = set(extracted.avoided_meal_tags)
        required_tags = set(extracted.required_meal_tags)
        requested_terms = set(extracted.requested_meal_terms)
        if not extracted.replace_meal_preferences:
            avoid_tags.update(replan_request.request.avoided_meal_tags)
            required_tags.update(replan_request.request.required_meal_tags)
            requested_terms.update(replan_request.request.requested_meal_terms)
        prefer_indoor = False
        for recommendation in recommendations:
            avoid_tags.update(recommendation.avoided_meal_tags)
            prefer_indoor = prefer_indoor or recommendation.prefer_indoor
        required_tags -= avoid_tags
        requested_terms -= {
            term for term in requested_terms if self._meal_term_tags(term) & avoid_tags
        }
        interests = set(request.interests)
        if prefer_indoor:
            interests.add("indoor")
        old_visit_ids = [item.spot.id for item in old_plan.items if item.kind == "visit"]
        named_spot_ids = self._planner.find_spot_ids_in_message(replan_request.update_message)
        removed_spot_ids = self._removed_spot_ids(
            old_visit_ids,
            named_spot_ids,
            replan_request.update_message,
            replan_request.replacement_spot_id,
        )
        changes_meals = bool(
            avoid_tags or required_tags or requested_terms or extracted.requested_meal_periods
        )
        if removed_spot_ids and not changes_meals:
            named_spot_ids = [
                spot_id for spot_id in named_spot_ids if not self._planner.is_meal_spot(spot_id)
            ]
        preferred_spot_id = (
            replan_request.replacement_spot_id
            or next(
                (spot_id for spot_id in named_spot_ids if spot_id not in removed_spot_ids), None
            )
            or replan_request.request.preferred_spot_id
        )
        if preferred_spot_id in removed_spot_ids:
            preferred_spot_id = replan_request.replacement_spot_id
        excluded_spot_ids = set(replan_request.request.excluded_spot_ids) | removed_spot_ids
        excluded_spot_ids.discard(preferred_spot_id)
        preserved_meal_spot_ids = (
            self._preserved_meal_spot_ids(old_plan, extracted)
            if replan_request.previous_itinerary is not None
            else {}
        )
        requested_meal_periods = (
            self._updated_meal_periods(
                old_plan,
                replan_request.request.requested_meal_periods,
                extracted,
            )
            if extracted.replace_meal_preferences
            else set(replan_request.request.requested_meal_periods)
            | extracted.requested_meal_periods
        )
        if requested_meal_periods:
            requested_meal_periods |= set(preserved_meal_spot_ids)
        request = request.model_copy(
            update={
                "avoided_meal_tags": avoid_tags,
                "required_meal_tags": required_tags,
                "requested_meal_terms": requested_terms,
                "requested_meal_periods": requested_meal_periods,
                "interests": interests,
                "preferred_spot_id": preferred_spot_id,
                "excluded_spot_ids": excluded_spot_ids,
            }
        )
        preserved_spot_ids = self._preserved_spot_ids(
            old_plan,
            replan_request.request,
            request,
            extracted,
            preferred_spot_id,
        )
        preserved_spot_ids -= removed_spot_ids
        preserved_spot_order = self._preserved_spot_order(
            old_visit_ids, preserved_spot_ids, removed_spot_ids, preferred_spot_id
        )
        reviewed_plan = self._review_coordinator.plan(
            request,
            preferred_spot_id,
            preserved_spot_ids,
            preserved_spot_order,
            preserved_meal_spot_ids,
        )
        new_plan = reviewed_plan.itinerary
        if new_plan is not None:
            issues = self._validator.validate(new_plan, request)
            if issues:
                raise ValueError("; ".join(issues))
        itinerary = new_plan or old_plan
        missing_information = []
        if new_plan is None:
            missing_information.append(
                "指定条件をすべて満たす旅程は見つからなかったため、直前の旅程を表示しています"
            )
        elif reviewed_plan.review.issues:
            missing_information.append(
                "希望条件の一部を満たせないため、旅程の確認が必要です"
            )
        old_ids = {item.spot.id for item in old_plan.items}
        new_ids = {item.spot.id for item in itinerary.items}
        return ReplanResponse(
            request=request,
            itinerary=itinerary,
            diff=ReplanningDiff(
                added_spot_ids=sorted(new_ids - old_ids),
                removed_spot_ids=sorted(old_ids - new_ids),
                rescheduled_spot_ids=self._rescheduled_spot_ids(old_plan, itinerary),
                agent_recommendations=recommendations,
            ),
            missing_information=missing_information,
            review=reviewed_plan.review,
        )

    @classmethod
    def _removed_spot_ids(
        cls,
        old_visit_ids: list[str],
        named_spot_ids: list[str],
        update_message: str,
        replacement_spot_id: str | None,
    ) -> set[str]:
        """Identify which existing visits the traveller asked to swap out."""
        if cls._CHANGE_INTENT.search(update_message):
            named = {spot_id for spot_id in named_spot_ids if spot_id in old_visit_ids}
            if named:
                return named
        if (
            replacement_spot_id is not None
            and replacement_spot_id not in old_visit_ids
            and old_visit_ids
        ):
            return {old_visit_ids[-1]}
        return set()

    @staticmethod
    def _preserved_spot_order(
        old_visit_ids: list[str],
        preserved_spot_ids: set[str],
        removed_spot_ids: set[str],
        preferred_spot_id: str | None,
    ) -> list[str]:
        order: list[str] = []
        for spot_id in old_visit_ids:
            if spot_id in removed_spot_ids:
                if (
                    preferred_spot_id is not None
                    and preferred_spot_id not in old_visit_ids
                    and preferred_spot_id not in order
                ):
                    order.append(preferred_spot_id)
                continue
            if spot_id in preserved_spot_ids:
                order.append(spot_id)
        return order

    @staticmethod
    def _preserved_meal_spot_ids(
        old_plan: Itinerary, extracted: ExtractedConditions
    ) -> dict[MealPeriod, str]:
        """Keep the meals the traveller did not ask to change."""
        observed: dict[MealPeriod, str] = {}
        for item in old_plan.items:
            if item.kind != "meal" or item.spot.id == "estimated-meal":
                continue
            period = MealPeriod.LUNCH if item.start_at.hour < 15 else MealPeriod.DINNER
            observed[period] = item.spot.id
        changes_meals = bool(
            extracted.replace_meal_preferences
            or extracted.required_meal_tags
            or extracted.avoided_meal_tags
            or extracted.requested_meal_terms
            or extracted.requested_meal_periods
        )
        if not changes_meals:
            return observed
        if not extracted.requested_meal_periods:
            return {}
        return {
            period: spot_id
            for period, spot_id in observed.items()
            if period not in extracted.requested_meal_periods
        }

    @staticmethod
    def _updated_meal_periods(
        old_plan: Itinerary,
        previous_periods: set[MealPeriod],
        extracted: ExtractedConditions,
    ) -> set[MealPeriod]:
        if not extracted.requested_meal_periods:
            return set(previous_periods)
        observed_periods = {
            MealPeriod.LUNCH if item.start_at.hour < 15 else MealPeriod.DINNER
            for item in old_plan.items
            if item.kind == "meal" and item.spot.id != "estimated-meal"
        }
        existing_periods = set(previous_periods) | observed_periods
        if len(existing_periods) > 1:
            return existing_periods | extracted.requested_meal_periods
        return set(extracted.requested_meal_periods)

    @staticmethod
    def _preserved_spot_ids(
        old_plan: Itinerary,
        previous_request: TripRequest,
        updated_request: TripRequest,
        extracted: ExtractedConditions,
        preferred_spot_id: str | None,
    ) -> set[str]:
        preserved = {
            item.spot.id
            for item in old_plan.items
            if item.kind == "visit" and item.spot.id != preferred_spot_id
        }
        filters: list[set[str]] = []
        if extracted.walking_load is not None:
            filters.append({
                item.spot.id
                for item in old_plan.items
                if item.kind == "visit"
                and item.spot.id != preferred_spot_id
                and (item.spot.indoor or item.spot.visit_minutes <= 60)
            })
        if updated_request.prefer_indoor and not previous_request.prefer_indoor:
            filters.append({
                item.spot.id
                for item in old_plan.items
                if item.kind == "visit"
                and item.spot.id != preferred_spot_id
                and item.spot.indoor
            })
        for candidates in filters:
            preserved &= candidates
        return preserved

    @staticmethod
    def _rescheduled_spot_ids(old_plan: Itinerary, new_plan: Itinerary) -> list[str]:
        def schedules_by_spot(
            plan: Itinerary,
        ) -> dict[tuple[str, str], list[tuple[object, object]]]:
            schedules: dict[tuple[str, str], list[tuple[object, object]]] = {}
            for item in plan.items:
                if item.kind == "return":
                    continue
                schedules.setdefault((item.spot.id, item.kind), []).append(
                    (item.start_at, item.end_at)
                )
            return schedules

        old_schedules = schedules_by_spot(old_plan)
        new_schedules = schedules_by_spot(new_plan)
        return sorted(
            spot_id
            for spot_id, kind in old_schedules
            if (spot_id, kind) in new_schedules
            and old_schedules[(spot_id, kind)] != new_schedules[(spot_id, kind)]
        )

    @staticmethod
    def _apply_extracted_conditions(
        request: TripRequest, update_message: str, extracted: ExtractedConditions
    ) -> TripRequest:
        update: dict[str, object] = {"message": f"{request.message}\n{update_message}".strip()}
        if extracted.travel_modes and re.search(
            r"車|タクシー|公共交通|バス|徒歩|歩(?:き|く)|電車", update_message
        ):
            update["travel_modes"] = extracted.travel_modes
        if extracted.interests:
            update["interests"] = set(request.interests) | extracted.interests
        if extracted.budget_yen is not None:
            update["budget_yen"] = extracted.budget_yen
        if extracted.departure_location:
            update["departure_location"] = extracted.departure_location
        if re.search(r"再訪|住んで|地元", update_message):
            update["profile"] = extracted.profile
        start_at = request.start_at
        end_at = request.end_at
        if extracted.start_hour is not None:
            start_at = start_at.replace(
                hour=extracted.start_hour, minute=extracted.start_minute or 0
            )
        if extracted.end_hour is not None:
            end_at = end_at.replace(hour=extracted.end_hour, minute=extracted.end_minute or 0)
        if extracted.travel_days:
            end_at = end_at.replace(hour=20, minute=0) + timedelta(days=extracted.travel_days - 1)
        if extracted.travel_month:
            target_year = start_at.year + (extracted.travel_month < start_at.month)
            trip_duration = end_at - start_at
            start_at = start_at.replace(
                year=target_year,
                month=extracted.travel_month,
                day=min(start_at.day, monthrange(target_year, extracted.travel_month)[1]),
            )
            end_at = start_at + trip_duration
        if extracted.walking_load is not None:
            update["walking_load"] = extracted.walking_load
        if end_at > start_at:
            update["start_at"] = start_at
            update["end_at"] = end_at
        return request.model_copy(update=update)
