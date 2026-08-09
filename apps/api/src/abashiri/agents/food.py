from abashiri.domain.models import AgentRecommendation


class FoodAgent:
    def recommend(self) -> AgentRecommendation:
        return AgentRecommendation(
            agent="food",
            message="食事制約に合わない候補を除外します。",
            avoided_meal_tags={"seafood"},
        )