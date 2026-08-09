import os
from datetime import datetime
from pathlib import Path

from abashiri.agents.concierge import Concierge
from abashiri.domain.models import (
    ConversationRequest,
    ConversationResponse,
    PartyMember,
    ReplanRequest,
    ReplanResponse,
    TripRequest,
)
from abashiri.orchestration.replanner import Replanner
from abashiri.planning.itinerary_planner import ItineraryPlanner
from abashiri.providers.catalog import CatalogProvider
from abashiri.providers.cosmos_plan_store import PlanStore
from abashiri.providers.visit_abashiri import VisitAbashiriProvider

_DEFAULT_START = datetime(2026, 8, 6, 15, 0)
_DEFAULT_END = datetime(2026, 8, 6, 18, 0)


class TripService:
    def __init__(self, concierge: Concierge | None = None) -> None:
        self._concierge = concierge or Concierge()
        self._planner = ItineraryPlanner(self._load_spots())
        self._replanner = Replanner(self._planner)
        self._store = PlanStore()

    @staticmethod
    def _load_spots() -> list:
        if os.getenv("ABASHIRI_LIVE_CATALOG_ENABLED", "false").lower() == "true":
            try:
                live_spots = VisitAbashiriProvider().list_spots()
                if live_spots:
                    return live_spots
            except OSError:
                pass
        catalog_path = Path(
            os.getenv(
                "ABASHIRI_CATALOG_PATH",
                Path(__file__).parents[3] / "data" / "seed" / "spots.json",
            )
        )
        return CatalogProvider(catalog_path).list_spots()

    def create_plan(self, conversation: ConversationRequest) -> ConversationResponse:
        conditions = self._concierge.extract(conversation.message)
        start_at = conversation.start_at or _DEFAULT_START.replace(
            hour=conditions.start_hour or _DEFAULT_START.hour
        )
        end_at = conversation.end_at or _DEFAULT_END.replace(
            hour=conditions.end_hour or _DEFAULT_END.hour
        )
        party = [
            PartyMember(
                kind="adult",
                count=conditions.adults or 1,
                age_range=conditions.adult_age_range,
            )
        ]
        if conditions.children:
            party.append(
                PartyMember(
                    kind="child", count=conditions.children, age_range=conditions.child_age_range
                )
            )
        request = TripRequest(
            message=conversation.message,
            start_at=start_at,
            end_at=end_at,
            departure_location=conditions.departure_location or "網走駅",
            party=party,
            budget_yen=conversation.budget_yen or conditions.budget_yen or 5000,
            travel_modes=conditions.travel_modes,
            profile=conditions.profile,
            interests=conditions.interests,
            avoided_meal_tags=conditions.avoided_meal_tags,
        )
        missing = []
        if conversation.end_at is None and conditions.end_hour is None:
            missing.append("終了時刻は18時として仮定しています")
        if conversation.budget_yen is None and conditions.budget_yen is None:
            missing.append("予算は5,000円として仮定しています")
        if conditions.departure_location is None:
            missing.append("出発地は網走駅として仮定しています")
        response = ConversationResponse(
            request=request,
            itinerary=self._planner.plan(request),
            missing_information=missing,
        )
        self._store.save(response)
        return response

    def replan(self, request: ReplanRequest) -> ReplanResponse:
        return self._replanner.replan(request)