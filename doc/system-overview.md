# システム概要

この文書は、現在実装されている網走コンシェルジュの構成と責務を示します。将来案を含む [architecture.md](architecture.md) ではなく、コードと Bicep に対応する運用上の概要を正とします。

## 全体構成

```mermaid
flowchart LR
    Browser[React / Vite Web] -->|SSE conversation API| Api[FastAPI API]
    Api --> Service[TripService]
    Service --> Concierge[Concierge]
    Concierge -->|configured| Foundry[Microsoft Foundry]
    Concierge -->|not configured| Rules[Rule extraction]
    Service --> Planning[ReviewCoordinator / Replanner]
    Planning --> Planner[ItineraryPlanner]
    Planner --> Catalog[Spot catalog]
    Planner --> Gtfs[GTFS timetable]
    Service --> Store[PlanStore]
    Store -->|configured| Cosmos[Azure Cosmos DB]
    Api --> Telemetry[Application Insights]
```

Web は `/api/conversations/stream` で新規旅程を要求し、`/api/conversations/replan` で変更を要求します。API は SSE で進捗と最終結果を返します。

## バックエンドの責務

| 層 | 主なモジュール | 責務 |
| --- | --- | --- |
| API | `api/routes/`、`api/sse.py` | 入力検証、SSE 応答、HTTP 公開 |
| サービス | `services/trip_service.py` | 条件抽出、既定値補完、旅程作成・保存の調停 |
| 条件抽出 | `agents/concierge.py`、`agents/framework.py` | Foundry の構造化出力、または規則ベースの条件抽出 |
| オーケストレーション | `orchestration/` | 専門エージェントの選択、再計画、レビューの調停 |
| 計画 | `planning/` | 候補の選別、時間・予算・食事・移動制約の検証、旅程の確定 |
| Provider | `providers/` | カタログ、GTFS、ライブカタログ、Cosmos DB のアダプター |
| ドメイン | `domain/` | Pydantic モデルと料理名の正規化 |

LLM はユーザー発話を `ExtractedConditions` に変換します。営業時間、移動、食事制約、予算、旅程順序の確定は `ItineraryPlanner` と reviewer が決定的に処理します。

## 新規計画と再計画

```mermaid
sequenceDiagram
    participant U as User
    participant W as Web
    participant A as API
    participant S as TripService
    participant C as Concierge
    participant P as Planner / Reviewer

    U->>W: 条件を入力
    W->>A: POST conversation stream
    A->>S: create_plan
    S->>C: extract conditions
    C-->>S: ExtractedConditions
    S->>P: plan and review
    P-->>S: itinerary and review
    S-->>A: response
    A-->>W: SSE progress and itinerary

    U->>W: 時刻・食事・候補を変更
    W->>A: POST replan
    A->>S: replan
    S->>P: preserve and replan
    P-->>S: itinerary diff
    A-->>W: updated itinerary and diff
```

再計画では、明示的に選択された候補や新しい条件を優先しつつ、既存の訪問スポットを可能な限り保持します。追加・削除だけでなく、時刻が変わったスポットも差分に含めます。

## Azure 構成

```mermaid
flowchart TB
    ACR[Azure Container Registry] --> APIApp[API Container App]
    ACR --> WebApp[Web Container App]
    APIApp --> Foundry[Microsoft Foundry]
    APIApp --> Cosmos[Cosmos DB]
    APIApp --> AppInsights[Application Insights]
    AppInsights --> Logs[Log Analytics Workspace]
    Identity[User-assigned Managed Identity] --> APIApp
    Identity --> WebApp
    Identity --> ACR
    Identity --> Foundry
    Identity --> Cosmos
```

[infra/main.bicep](../infra/main.bicep) が Container Apps、ACR、Cosmos DB、Foundry、Application Insights、Log Analytics を組み立てます。API の managed identity には ACR pull、Cosmos のデータ書き込み、Foundry 呼び出しの権限を付与します。

## デプロイフロー

```mermaid
flowchart LR
    CI[CI: test, lint, build] --> Dev[Deploy dev]
    Manual[Manual dispatch] --> Staging[Deploy staging]
    Manual --> Prod[Deploy prod]
    Dev --> ACR1[Environment ACR]
    Staging --> ACR2[Environment ACR]
    Prod --> ACR3[Environment ACR]
    ACR1 --> CA1[dev Container Apps]
    ACR2 --> CA2[staging Container Apps]
    ACR3 --> CA3[prod Container Apps]
```

- `deploy-dev.yml` は `main` の CI 成功後に自動実行されます。
- `deploy-staging.yml` と `deploy-prod.yml` は手動実行です。実行画面で選んだブランチのコミット SHA を immutable image tag として使用します。
- staging/prod の GitHub Environment には `AZURE_ENV_NAME`、`AZURE_LOCATION`、`AZURE_RESOURCE_GROUP`、`AZURE_CLIENT_ID`、`AZURE_TENANT_ID`、`AZURE_SUBSCRIPTION_ID` を設定します。prod には承認者を設定することを推奨します。
- 各ワークフローは Bicep の `what-if` を実行してから同じ immutable image reference でデプロイします。

## 関連文書

- [agent-flow.md](agent-flow.md): エージェント選択、レビュー、再計画の詳細フロー
- [data-governance.md](data-governance.md): カタログと GTFS のデータ管理
- [demo-runbook.md](demo-runbook.md): デモ時の運用確認