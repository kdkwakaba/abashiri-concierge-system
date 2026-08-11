from abashiri.domain.models import Itinerary, TripRequest


class ConstraintValidator:
    def validate(self, itinerary: Itinerary, request: TripRequest) -> list[str]:
        issues: list[str] = []
        for item in itinerary.items:
            if item.end_at > request.end_at:
                issues.append(f"{item.spot.name}: 終了時刻を超えています")
            if item.spot.id in request.visited_spot_ids:
                issues.append(f"{item.spot.name}: 訪問済みです")
            if item.spot.meal_tags & request.avoided_meal_tags:
                issues.append(f"{item.spot.name}: 食事制約に合いません")
        if request.budget_yen is not None and itinerary.total_cost_yen > request.budget_yen:
            issues.append("予算を超えています")
        return issues