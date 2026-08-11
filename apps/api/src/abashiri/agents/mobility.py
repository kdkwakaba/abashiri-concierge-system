from abashiri.agents.instruction_loader import load_instruction
from abashiri.domain.models import AgentRecommendation


class MobilityAgent:
    @property
    def instructions(self) -> str:
        return load_instruction("mobility")

    def recommend(self) -> AgentRecommendation:
        return AgentRecommendation(agent="mobility", message="移動条件を再確認します。")