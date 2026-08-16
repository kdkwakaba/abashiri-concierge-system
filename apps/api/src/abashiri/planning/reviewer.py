from datetime import datetime

from abashiri.domain.meal_preferences import matches_meal_terms
from abashiri.domain.models import (
    Itinerary,
    MealPeriod,
    PlanReview,
    ReviewIssue,
    ReviewIssueType,
    Spot,
    TripRequest,
)


class ItineraryReviewer:
    """Verify proposed items against structured trip and catalog constraints."""

    def review(self, itinerary: Itinerary, request: TripRequest) -> PlanReview:
        issues: list[ReviewIssue] = []
        meals = []
        for item in itinerary.items:
            if item.kind == "return":
                if item.end_at > request.end_at:
                    issues.append(
                        ReviewIssue(
                            type=ReviewIssueType.TIME_WINDOW,
                            message=f"{request.return_location}への帰着時刻に間に合いません",
                            spot_id=item.spot.id,
                        )
                    )
                continue
            self._review_item(item.start_at, item.end_at, item.spot, request, issues)
            if item.kind == "meal":
                meals.append(item)

        self._review_meals(meals, request, issues)
        return PlanReview(issues=issues)

    @staticmethod
    def _review_item(
        start_at: datetime,
        end_at: datetime,
        spot: Spot,
        request: TripRequest,
        issues: list[ReviewIssue],
    ) -> None:
        if end_at > request.end_at:
            issues.append(
                ReviewIssue(
                    type=ReviewIssueType.TIME_WINDOW,
                    message=f"{spot.name}の終了時刻が希望時刻を超えています",
                    spot_id=spot.id,
                )
            )
        if spot.available_months and start_at.month not in spot.available_months:
            issues.append(
                ReviewIssue(
                    type=ReviewIssueType.SEASONAL_AVAILABILITY,
                    message=f"{spot.name}はこの時期に利用できません",
                    spot_id=spot.id,
                )
            )
        opening = datetime.combine(start_at.date(), spot.open_time, tzinfo=start_at.tzinfo)
        closing = datetime.combine(start_at.date(), spot.close_time, tzinfo=start_at.tzinfo)
        if start_at < opening or end_at > closing:
            issues.append(
                ReviewIssue(
                    type=ReviewIssueType.OPERATING_HOURS,
                    message=f"{spot.name}の営業時間外です",
                    spot_id=spot.id,
                )
            )

    @staticmethod
    def _review_meals(meals: list[object], request: TripRequest, issues: list[ReviewIssue]) -> None:
        real_meals = [meal for meal in meals if meal.spot.id != "estimated-meal"]
        if request.required_meal_tags and not any(
            request.required_meal_tags <= meal.spot.meal_tags for meal in real_meals
        ):
            issues.append(
                ReviewIssue(
                    type=ReviewIssueType.MEAL_PREFERENCE,
                    message="希望する食事内容に合う店舗を確保できませんでした",
                )
            )
        if request.requested_meal_terms and not any(
            ItineraryReviewer._matches_requested_meal_terms(meal.spot, request.requested_meal_terms)
            for meal in real_meals
        ):
            issues.append(
                ReviewIssue(
                    type=ReviewIssueType.MEAL_PREFERENCE,
                    message="希望する料理を提供する店舗を確保できませんでした",
                )
            )
        if request.requested_meal_periods and not real_meals:
            issues.append(
                ReviewIssue(
                    type=ReviewIssueType.MEAL_PREFERENCE,
                    message="希望する食事時間帯に利用できる店舗を確保できませんでした",
                )
            )
        if MealPeriod.LUNCH in request.requested_meal_periods and not any(
            meal.start_at.hour < 15 for meal in real_meals
        ):
            issues.append(
                ReviewIssue(
                    type=ReviewIssueType.TIME_WINDOW,
                    message="ランチ希望時間帯に食事を確保できませんでした",
                )
            )
        if MealPeriod.DINNER in request.requested_meal_periods and not any(
            meal.start_at.hour >= 18 for meal in real_meals
        ):
            issues.append(
                ReviewIssue(
                    type=ReviewIssueType.TIME_WINDOW,
                    message="夕食希望時間帯に食事を確保できませんでした",
                )
            )
        for meal in real_meals:
            if meal.spot.meal_tags & request.avoided_meal_tags:
                issues.append(
                    ReviewIssue(
                        type=ReviewIssueType.MEAL_PREFERENCE,
                        message=f"{meal.spot.name}が避けたい食事内容に該当します",
                        spot_id=meal.spot.id,
                    )
                )


    @staticmethod
    def _matches_requested_meal_terms(spot: Spot, terms: set[str]) -> bool:
        return matches_meal_terms(spot.name, spot.description, spot.meal_tags, terms)