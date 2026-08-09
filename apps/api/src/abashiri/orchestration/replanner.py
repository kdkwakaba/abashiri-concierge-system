from abashiri.domain.models import ReplanningDiff, ReplanRequest, ReplanResponse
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
        recommendations = self._router.select(replan_request.update_message)
        avoid_tags = set(replan_request.request.avoided_meal_tags)
        prefer_indoor = False
        for recommendation in recommendations:
            avoid_tags.update(recommendation.avoided_meal_tags)
            prefer_indoor = prefer_indoor or recommendation.prefer_indoor
        interests = set(replan_request.request.interests)
        if prefer_indoor:
            interests.add("indoor")
        preferred_spot_id = (
            replan_request.replacement_spot_id or replan_request.request.preferred_spot_id
        )
        request = replan_request.request.model_copy(
            update={
                "avoided_meal_tags": avoid_tags,
                "interests": interests,
                "preferred_spot_id": preferred_spot_id,
            }
        )
        old_plan = self._planner.plan(replan_request.request)
        new_plan = self._planner.plan(request, preferred_spot_id)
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