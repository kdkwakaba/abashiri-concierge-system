from abashiri.agents.food import FoodAgent
from abashiri.agents.local_guide import LocalGuideAgent
from abashiri.agents.mobility import MobilityAgent
from abashiri.agents.weather_safety import WeatherSafetyAgent
from abashiri.domain.models import AgentRecommendation, ReviewIssueType


class RecommendationRouter:
    """Select only the deterministic specialist checks needed for an update."""

    def select(self, update_message: str) -> list[AgentRecommendation]:
        recommendations: list[AgentRecommendation] = []
        if any(word in update_message for word in ("雨", "雪", "寒", "暑")):
            recommendations.append(WeatherSafetyAgent().recommend())
        if any(
            word in update_message
            for word in (
                "生もの",
                "海鮮",
                "アレルギー",
                "苦手",
                "肉料理",
                "ステーキ",
                "焼肉",
                "ランチ",
                "夕食",
                "晩ご飯",
                "ディナー",
            )
        ):
            recommendations.append(FoodAgent().recommend())
        if any(word in update_message for word in ("歩け", "車", "バス", "タクシー", "移動")):
            recommendations.append(MobilityAgent().recommend())
        if not recommendations:
            recommendations.append(LocalGuideAgent().recommend())
        return recommendations

    def select_for_review(self, issue_types: set[ReviewIssueType]) -> list[AgentRecommendation]:
        recommendations: list[AgentRecommendation] = []
        if ReviewIssueType.MEAL_PREFERENCE in issue_types:
            recommendations.append(FoodAgent().recommend())
        if ReviewIssueType.TRANSIT_FEASIBILITY in issue_types:
            recommendations.append(MobilityAgent().recommend())
        if (
            ReviewIssueType.OPERATING_HOURS in issue_types
            or ReviewIssueType.SEASONAL_AVAILABILITY in issue_types
        ):
            recommendations.append(LocalGuideAgent().recommend())
        if ReviewIssueType.TIME_WINDOW in issue_types:
            recommendations.append(MobilityAgent().recommend())
        return recommendations or [LocalGuideAgent().recommend()]
