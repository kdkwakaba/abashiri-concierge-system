from abashiri.agents.instruction_loader import load_instruction
from abashiri.domain.models import AgentRecommendation


class LocalGuideAgent:
    @property
    def instructions(self) -> str:
        return load_instruction("local_guide")

    def recommend(self) -> AgentRecommendation:
        return AgentRecommendation(
            agent="local_guide", message="既存条件を保ったまま候補を見直します。"
        )