from abashiri.agents.instruction_loader import load_instruction
from abashiri.domain.models import AgentRecommendation


class FoodAgent:
    @property
    def instructions(self) -> str:
        return load_instruction("food")

    def recommend(self) -> AgentRecommendation:
        return AgentRecommendation(
            agent="food",
            message="食事制約に合わない候補を除外します。",
            avoided_meal_tags={"seafood"},
        )