from abashiri.agents.instruction_loader import load_instruction
from abashiri.domain.models import AgentRecommendation


class WeatherSafetyAgent:
    @property
    def instructions(self) -> str:
        return load_instruction("weather_safety")

    def recommend(self) -> AgentRecommendation:
        return AgentRecommendation(
            agent="weather_safety",
            message="天候を考慮して屋内候補を優先します。",
            prefer_indoor=True,
        )