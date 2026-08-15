from dataclasses import dataclass

from abashiri.domain.models import Itinerary, PlanReview, TripRequest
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
    ) -> ReviewedPlan:
        rechecked_agents: list[str] = []
        for attempt in range(1, self._MAX_ATTEMPTS + 1):
            itinerary = self._planner.plan(request, preferred_spot_id, preserved_spot_ids)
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
        return ReviewedPlan(
            itinerary=None,
            review=review.model_copy(update={"rechecked_agents": rechecked_agents}),
        )