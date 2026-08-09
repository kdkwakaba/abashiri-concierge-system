from abashiri.domain.models import AgentRecommendation


class MobilityAgent:
    def recommend(self) -> AgentRecommendation:
        return AgentRecommendation(agent="mobility", message="移動条件を再確認します。")