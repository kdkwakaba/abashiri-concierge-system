import os
from calendar import monthrange
from datetime import datetime, timedelta, timezone
from pathlib import Path

from abashiri.agents.concierge import Concierge, ExtractedConditions
from abashiri.domain.models import (
    ConversationRequest,
    ConversationResponse,
    PartyMember,
    ReplanRequest,
    ReplanResponse,
    TripRequest,
    WalkingLoad,
)
from abashiri.orchestration.replanner import Replanner
from abashiri.orchestration.review_coordinator import ReviewCoordinator
from abashiri.planning.itinerary_planner import ItineraryPlanner
from abashiri.providers.catalog import CatalogProvider
from abashiri.providers.cosmos_plan_store import PlanStore
from abashiri.providers.transit_timetable import TransitTimetableProvider
from abashiri.providers.visit_abashiri import VisitAbashiriProvider

_ABASHIRI_TIMEZONE = timezone(timedelta(hours=9), name="JST")
_DEFAULT_START_HOUR = 10
_DEFAULT_END_HOUR = 20


class TripService:
    def __init__(self, concierge: Concierge | None = None) -> None:
        self._concierge = concierge or Concierge()
        self._planner = ItineraryPlanner(self._load_spots(), self._load_transit_timetable())
        self._review_coordinator = ReviewCoordinator(self._planner)
        self._replanner = Replanner(self._planner, review_coordinator=self._review_coordinator)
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

    @staticmethod
    def _load_transit_timetable() -> TransitTimetableProvider | None:
        timetable_path = Path(
            os.getenv(
                "ABASHIRI_GTFS_PATH",
                Path(__file__).parents[3] / "data" / "gtfs" / "abashiri_bus.zip",
            )
        )
        if not timetable_path.is_file():
            return None
        try:
            return TransitTimetableProvider.from_zip(timetable_path)
        except (OSError, ValueError):
            return None

    def create_plan(self, conversation: ConversationRequest) -> ConversationResponse:
        conditions = (
            self._concierge.extract(conversation.message)
            if conversation.message
            else ExtractedConditions()
        )
        default_date = datetime.now(_ABASHIRI_TIMEZONE).date()
        current_date = datetime.now(_ABASHIRI_TIMEZONE).date()
        default_date = current_date.replace(
            month=conditions.travel_month or current_date.month,
            day=min(
                current_date.day,
                monthrange(current_date.year, conditions.travel_month or current_date.month)[1],
            ),
        )
        if default_date < current_date:
            default_date = default_date.replace(year=default_date.year + 1)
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
        if conversation.adult_count is not None or conversation.child_count is not None:
            party = []
            if conversation.adult_count:
                party.append(PartyMember(kind="adult", count=conversation.adult_count))
            if conversation.child_count:
                party.append(PartyMember(kind="child", count=conversation.child_count))
        else:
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
                        kind="child",
                        count=conditions.children,
                        age_range=conditions.child_age_range,
                    )
                )
        request = TripRequest(
                    message=conversation.message or "固定入力から旅程を作成",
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
            travel_modes=conversation.travel_modes or conditions.travel_modes,
            profile=conditions.profile,
            interests=(
                {interest.value for interest in conversation.interests}
                if conversation.interests is not None
                else conditions.interests
            ),
            avoided_meal_tags=conditions.avoided_meal_tags,
            required_meal_tags=conditions.required_meal_tags,
            requested_meal_periods=conditions.requested_meal_periods,
            walking_load=(
                conversation.walking_load or conditions.walking_load or WalkingLoad.STANDARD
            ),
            prefer_indoor=(
                conversation.prefer_indoor
                if conversation.prefer_indoor is not None
                else False
            ),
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
        reviewed_plan = self._review_coordinator.plan(request)
        if reviewed_plan.itinerary is None:
            missing.append("指定条件をすべて満たす旅程は見つかりませんでした")
        response = ConversationResponse(
            request=request,
            itinerary=reviewed_plan.itinerary,
            missing_information=missing,
            review=reviewed_plan.review,
        )
        if response.itinerary is not None:
            self._store.save(response)
        return response

    def replan(self, request: ReplanRequest) -> ReplanResponse:
        return self._replanner.replan(request)