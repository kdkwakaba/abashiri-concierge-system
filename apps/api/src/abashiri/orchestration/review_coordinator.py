from dataclasses import dataclass

from abashiri.domain.models import (
    Itinerary,
    MealPeriod,
    PlanReview,
    ReviewIssueType,
    TripRequest,
)
from abashiri.orchestration.router import RecommendationRouter
from abashiri.planning.itinerary_planner import ItineraryPlanner
from abashiri.planning.reviewer import ItineraryReviewer


@dataclass(frozen=True)
class ReviewedPlan:
    itinerary: Itinerary | None
    review: PlanReview


class ReviewCoordinator:
    """Generate plans only after all deterministic constraints have been reviewed."""

    _MAX_ATTEMPTS = 3

    def __init__(
        self,
        planner: ItineraryPlanner,
        router: RecommendationRouter | None = None,
        reviewer: ItineraryReviewer | None = None,
    ) -> None:
        self._planner = planner
        self._router = router or RecommendationRouter()
        self._reviewer = reviewer or ItineraryReviewer()

    def plan(
        self,
        request: TripRequest,
        preferred_spot_id: str | None = None,
        preserved_spot_ids: set[str] | None = None,
        preserved_spot_order: list[str] | None = None,
        preserved_meal_spot_ids: dict[MealPeriod, str] | None = None,
    ) -> ReviewedPlan:
        rechecked_agents: list[str] = []
        for attempt in range(1, self._MAX_ATTEMPTS + 1):
            itinerary = self._planner.plan(
                request,
                preferred_spot_id,
                preserved_spot_ids,
                preserved_spot_order=preserved_spot_order,
                preserved_meal_spot_ids=preserved_meal_spot_ids,
            )
            review = self._reviewer.review(itinerary, request).model_copy(
                update={"attempts": attempt, "rechecked_agents": rechecked_agents}
            )
            if review.passed:
                return ReviewedPlan(itinerary=itinerary, review=review)
            if attempt < self._MAX_ATTEMPTS:
                rechecked_agents.extend(
                    recommendation.agent
                    for recommendation in self._router.select_for_review(
                        {issue.type for issue in review.issues}
                    )
                )
        alternative = self._plan_meal_alternative(
            request,
            preferred_spot_id,
            preserved_spot_ids,
            preserved_spot_order,
            review,
            preserved_meal_spot_ids,
        )
        if alternative is not None:
            return alternative
        return ReviewedPlan(
            itinerary=None,
            review=review.model_copy(update={"rechecked_agents": rechecked_agents}),
        )

    def _plan_meal_alternative(
        self,
        request: TripRequest,
        preferred_spot_id: str | None,
        preserved_spot_ids: set[str] | None,
        preserved_spot_order: list[str] | None,
        strict_review: PlanReview,
        preserved_meal_spot_ids: dict[MealPeriod, str] | None = None,
    ) -> ReviewedPlan | None:
        if request.requested_meal_terms:
            return None
        if any(
            issue.type is not ReviewIssueType.MEAL_PREFERENCE
            and not (issue.type is ReviewIssueType.TIME_WINDOW and issue.spot_id is None)
            for issue in strict_review.issues
        ):
            return None
        alternative_avoided_tags = set(request.avoided_meal_tags)
        if "meat" in request.required_meal_tags:
            alternative_avoided_tags.add("seafood")
        for update in (
            {
                "required_meal_tags": set(),
                "avoided_meal_tags": alternative_avoided_tags,
            },
            {
                "required_meal_tags": set(),
                "requested_meal_periods": set(),
                "avoided_meal_tags": alternative_avoided_tags,
            },
        ):
            relaxed_request = request.model_copy(update=update)
            itinerary = self._planner.plan(
                relaxed_request,
                preferred_spot_id,
                preserved_spot_ids,
                allow_constrained_estimated_meal=True,
                preserved_spot_order=preserved_spot_order,
                preserved_meal_spot_ids=preserved_meal_spot_ids,
            )
            if not any(item.kind == "meal" for item in itinerary.items):
                continue
            alternative_review = self._reviewer.review(itinerary, request)
            if not self._has_only_relaxable_meal_issues(alternative_review, itinerary):
                continue
            message = (
                "希望に完全一致する食事候補がないため、避けたい食材を除いた代替案を提案しています。"
            )
            return ReviewedPlan(
                itinerary=itinerary.model_copy(
                    update={"assumptions": [*itinerary.assumptions, message]}
                ),
                review=alternative_review.model_copy(
                    update={"attempts": self._MAX_ATTEMPTS + 1}
                ),
            )
        return None

    @staticmethod
    def _has_only_relaxable_meal_issues(review: PlanReview, itinerary: Itinerary) -> bool:
        meal_ids = {item.spot.id for item in itinerary.items if item.kind == "meal"}
        return all(
            issue.type is ReviewIssueType.MEAL_PREFERENCE
            or (
                issue.type is ReviewIssueType.TIME_WINDOW
                and (issue.spot_id is None or issue.spot_id in meal_ids)
            )
            for issue in review.issues
        )