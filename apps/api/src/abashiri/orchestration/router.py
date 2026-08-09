from abashiri.agents.food import FoodAgent
from abashiri.agents.local_guide import LocalGuideAgent
from abashiri.agents.mobility import MobilityAgent
from abashiri.agents.weather_safety import WeatherSafetyAgent
from abashiri.domain.models import AgentRecommendation


class RecommendationRouter:
    """Select only the deterministic specialist checks needed for an update."""

    def select(self, update_message: str) -> list[AgentRecommendation]:
        recommendations: list[AgentRecommendation] = []
        if any(word in update_message for word in ("雨", "雪", "寒", "暑")):
            recommendations.append(WeatherSafetyAgent().recommend())
        if any(word in update_message for word in ("生もの", "海鮮", "アレルギー", "苦手")):
            recommendations.append(FoodAgent().recommend())
        if any(word in update_message for word in ("歩け", "車", "バス", "タクシー", "移動")):
            recommendations.append(MobilityAgent().recommend())
        if not recommendations:
            recommendations.append(LocalGuideAgent().recommend())
        return recommendations