from abashiri.domain.models import AgentRecommendation


class LocalGuideAgent:
    def recommend(self) -> AgentRecommendation:
        return AgentRecommendation(
            agent="local_guide", message="既存条件を保ったまま候補を見直します。"
        )