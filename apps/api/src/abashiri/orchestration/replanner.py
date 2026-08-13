import re
from calendar import monthrange
from datetime import timedelta

from abashiri.agents.concierge import Concierge, ExtractedConditions
from abashiri.domain.models import ReplanningDiff, ReplanRequest, ReplanResponse, TripRequest
from abashiri.orchestration.router import RecommendationRouter
from abashiri.planning.itinerary_planner import ItineraryPlanner
from abashiri.planning.validator import ConstraintValidator


class Replanner:
    def __init__(
        self,
        planner: ItineraryPlanner,
        router: RecommendationRouter | None = None,
        validator: ConstraintValidator | None = None,
    ) -> None:
        self._planner = planner
        self._router = router or RecommendationRouter()
        self._validator = validator or ConstraintValidator()

    def replan(self, replan_request: ReplanRequest) -> ReplanResponse:
        old_plan = replan_request.previous_itinerary or self._planner.plan(replan_request.request)
        recommendations = self._router.select(replan_request.update_message)
        extracted = Concierge().extract(replan_request.update_message)
        request = self._apply_extracted_conditions(
            replan_request.request, replan_request.update_message, extracted
        )
        avoid_tags = set(replan_request.request.avoided_meal_tags)
        avoid_tags.update(extracted.avoided_meal_tags)
        prefer_indoor = False
        for recommendation in recommendations:
            avoid_tags.update(recommendation.avoided_meal_tags)
            prefer_indoor = prefer_indoor or recommendation.prefer_indoor
        interests = set(request.interests)
        if prefer_indoor:
            interests.add("indoor")
        preferred_spot_id = (
            replan_request.replacement_spot_id or replan_request.request.preferred_spot_id
        )
        request = request.model_copy(
            update={
                "avoided_meal_tags": avoid_tags,
                "interests": interests,
                "preferred_spot_id": preferred_spot_id,
            }
        )
        preserved_spot_ids = {item.spot.id for item in old_plan.items if item.kind == "visit"}
        new_plan = self._planner.plan(request, preferred_spot_id, preserved_spot_ids)
        issues = self._validator.validate(new_plan, request)
        if issues:
            raise ValueError("; ".join(issues))
        old_ids = {item.spot.id for item in old_plan.items}
        new_ids = {item.spot.id for item in new_plan.items}
        return ReplanResponse(
            request=request,
            itinerary=new_plan,
            diff=ReplanningDiff(
                added_spot_ids=sorted(new_ids - old_ids),
                removed_spot_ids=sorted(old_ids - new_ids),
                agent_recommendations=recommendations,
            ),
            missing_information=[],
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