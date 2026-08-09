from abashiri.domain.models import AgentRecommendation


class WeatherSafetyAgent:
    def recommend(self) -> AgentRecommendation:
        return AgentRecommendation(
            agent="weather_safety",
            message="天候を考慮して屋内候補を優先します。",
            prefer_indoor=True,
        )