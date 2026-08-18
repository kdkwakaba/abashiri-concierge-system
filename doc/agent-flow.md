# Agent Processing Flow

## Replanning contract

再計画は、更新メッセージで指定された条件だけを変更対象とします。食事や時間の部分変更では、既存の観光スポットと訪問順を保持し、必要な場合だけ時刻を再調整します。候補交換は選択されたスポットだけを入れ替えます。雨天や歩行負荷の変更では、影響を受けるスポットだけを差し替えます。

新しい旅程がレビューを通過しない場合は採用せず、直前の旅程を表示して未充足条件を返します。食事条件などを暗黙に緩和して、成功した旅程として表示してはいけません。Web は再計画操作ごとに request と itinerary のスナップショットを作り、古い操作のレスポンスを最新結果へ適用しません。

This document describes the implemented agent processing flow.

## Initial planning

```mermaid
flowchart TD
    User[User] --> API[Conversation API]
    API --> Safety[Input safety validation]
    Safety --> Service[TripService]

    Service --> Concierge[Concierge]
    Concierge --> Foundry{Foundry configured?}
    Foundry -->|Yes| LLM[Azure Foundry structured output]
    Foundry -->|No| Rules[Rule-based condition extraction]
    LLM --> Conditions[ExtractedConditions]
    Rules --> Conditions

    Conditions --> Request[Build TripRequest]
    Request --> Coordinator[ReviewCoordinator]
    Coordinator --> Planner[ItineraryPlanner]
    Planner --> Reviewer[ItineraryReviewer]
    Reviewer --> Passed{Constraints passed?}

    Passed -->|Yes| Response[Conversation response]
    Passed -->|No: retry up to 3 times| ReviewRouter[RecommendationRouter]
    ReviewRouter --> Specialist[Select specialist agents]
    Specialist --> Coordinator
    Passed -->|No: final failure| MealFallback[Try relaxed meal alternative]
    MealFallback --> Response

    Response --> Store[PlanStore]
    Store --> API
```

## Agent responsibilities

```mermaid
flowchart LR
    Concierge[Concierge]
    Food[FoodAgent]
    Weather[WeatherSafetyAgent]
    Mobility[MobilityAgent]
    Guide[LocalGuideAgent]

    Concierge --> C1[Extract time, party, budget, and departure]
    Concierge --> C2[Extract travel modes, interests, and walking load]
    Concierge --> C3[Extract meal preferences]
    C1 --> Request[TripRequest]
    C2 --> Request
    C3 --> Request

    Food --> F1[Meal constraint recommendation]
    Weather --> W1[Indoor preference recommendation]
    Mobility --> M1[Mobility review recommendation]
    Guide --> G1[Keep existing conditions and review candidates]

    F1 --> Recommendation[AgentRecommendation]
    W1 --> Recommendation
    M1 --> Recommendation
    G1 --> Recommendation
```

## Replanning

```mermaid
flowchart TD
    Replan[POST /api/conversations/replan] --> Router[RecommendationRouter.select]
    Router --> Keywords{Update message keywords}
    Keywords -->|Weather words| Weather[WeatherSafetyAgent]
    Keywords -->|Meal words| Food[FoodAgent]
    Keywords -->|Mobility words| Mobility[MobilityAgent]
    Keywords -->|No match| Guide[LocalGuideAgent]

    Weather --> Recommendations[Collect recommendations]
    Food --> Recommendations
    Mobility --> Recommendations
    Guide --> Recommendations

    Replan --> Concierge[Concierge extracts updated conditions]
    Concierge --> Merge[Merge with the existing TripRequest]
    Recommendations --> Merge
    Merge --> Preserve[Preserve existing visit spots when possible]
    Preserve --> ReReview[ReviewCoordinator plans and reviews]
    ReReview --> Validate[ConstraintValidator]
    Validate --> Diff[Build itinerary diff]
    Diff --> Result[ReplanResponse]
```

## Notes

- `Concierge` is the only agent that can invoke Azure Foundry. When Foundry is not configured, it uses deterministic rule-based extraction.
- Specialist agents return `AgentRecommendation` values. In the current implementation, the weather recommendation affects replanning by requesting indoor candidates.
- During the review loop, specialist selection is recorded in the review result. The planner itself is retried with the same request unless the meal fallback path applies.
