import os
from calendar import monthrange
from datetime import datetime, timedelta, timezone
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

_ABASHIRI_TIMEZONE = timezone(timedelta(hours=9), name="JST")
_DEFAULT_START_HOUR = 10
_DEFAULT_END_HOUR = 20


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
        default_date = datetime.now(_ABASHIRI_TIMEZONE).date()
        current_date = datetime.now(_ABASHIRI_TIMEZONE).date()
        default_date = current_date.replace(
            month=conditions.travel_month or current_date.month,
            day=min(
                current_date.day,
                monthrange(current_date.year, conditions.travel_month or current_date.month)[1],
            ),
        )
        start_at = conversation.start_at or datetime.combine(
            default_date,
            datetime.min.time(),
            tzinfo=_ABASHIRI_TIMEZONE,
        ).replace(
            hour=(
                conditions.start_hour
                if conditions.start_hour is not None
                else _DEFAULT_START_HOUR
            ),
            minute=conditions.start_minute or 0,
        )
        end_at = conversation.end_at or datetime.combine(
            start_at.date(),
            datetime.min.time(),
            tzinfo=start_at.tzinfo,
        ).replace(
            hour=conditions.end_hour if conditions.end_hour is not None else _DEFAULT_END_HOUR,
            minute=conditions.end_minute or 0,
        )
        if conversation.end_at is None and conditions.travel_days:
            end_at += timedelta(days=conditions.travel_days - 1)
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
            return_location="網走駅",
            party=party,
            budget_yen=(
                conversation.budget_yen
                if conversation.budget_yen is not None
                else conditions.budget_yen
            ),
            travel_modes=conditions.travel_modes,
            profile=conditions.profile,
            interests=conditions.interests,
            avoided_meal_tags=conditions.avoided_meal_tags,
        )
        missing = []
        if (
            conversation.start_at is None
            and conditions.start_hour is None
            and conversation.end_at is None
            and conditions.end_hour is None
        ):
            missing.append("開始時刻は10時、終了時刻は20時として仮定しています")
        elif conversation.end_at is None and conditions.end_hour is None:
            missing.append("終了時刻は20時として仮定しています")
        if conversation.budget_yen is None and conditions.budget_yen is None:
            missing.append("予算の上限は設定していません")
        if conditions.departure_location is None:
            missing.append("出発地は網走駅として仮定しています")
        missing.append(f"帰着地は{request.return_location}として、終了時刻までに戻る行程にしています")
        response = ConversationResponse(
            request=request,
            itinerary=self._planner.plan(request),
            missing_information=missing,
        )
        self._store.save(response)
        return response

    def replan(self, request: ReplanRequest) -> ReplanResponse:
        return self._replanner.replan(request)