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
    User[利用者のブラウザ]
    ACR[Azure Container Registry]
    Identity[ユーザー割り当てマネージド ID]

    subgraph CAE[Azure Container Apps Environment]
        Web[Web Container App<br/>React / Nginx<br/>外部 Ingress : 8080]
        API[API Container App<br/>FastAPI<br/>外部 Ingress : 8000]
    end

    subgraph Foundry[Microsoft Foundry]
        Project[Foundry Project]
        Model[Chat model deployment]
        Project --> Model
    end

    subgraph Cosmos[Azure Cosmos DB for NoSQL]
        Database[concierge database]
        Plans[plans container<br/>partition key: /planId<br/>TTL]
        Database --> Plans
    end

    AppInsights[Application Insights]
    Logs[Log Analytics Workspace]

    User -->|HTTPS| Web
    User -->|HTTPS / SSE| API
    Web -->|API_URL| API
    ACR -->|コンテナ イメージ| Web
    ACR -->|コンテナ イメージ| API
    API -->|Responses API| Model
    API -->|旅程の保存・取得| Plans
    API -->|OpenTelemetry| AppInsights
    AppInsights -->|ワークスペースベース| Logs

    Identity -.->|ACR Pull| ACR
    Identity -.->|Cosmos DB Built-in Data Contributor| Cosmos
    Identity -.->|Cognitive Services User| Foundry
    Identity -.->|割り当て| Web
    Identity -.->|割り当て| API
```

### 構成とアクセス制御

[infra/main.bicep](../infra/main.bicep) は、環境ごとに Container Apps、ACR、Cosmos DB、Foundry、Application Insights、Log Analytics を作成します。Web と API は同じ Container Apps Environment で動作し、どちらも外部 Ingress を持ちます。Web は実行時に API の HTTPS URL を `API_URL` として使用します。

同一のユーザー割り当てマネージド ID を両コンテナアプリに割り当てます。Bicep はこの ID に ACR の `AcrPull`、Cosmos DB の `Cosmos DB Built-in Data Contributor`、Foundry の `Cognitive Services User` を付与します。API だけが Foundry、Cosmos DB、Application Insights の接続設定を受け取るため、これらのデータプレーンへアクセスします。Foundry はローカルキー認証を無効化し、API はマネージド ID のトークンで呼び出します。

### 利用者要求の流れ

```mermaid
sequenceDiagram
    participant U as 利用者
    participant W as Web Container App
    participant A as API Container App
    participant F as Foundry model deployment
    participant C as Cosmos DB plans
    participant I as Application Insights

    U->>W: HTTPS で画面を開く
    U->>A: HTTPS で会話・再計画を要求
    W->>A: API_URL 経由で API を呼び出す
    A->>F: マネージド ID で Responses API を呼び出す
    F-->>A: 構造化された条件抽出結果
    A->>C: 旅程を保存または取得する
    A->>I: トレースとメトリックを送信する
    A-->>U: SSE で進捗と旅程を返す
```

この図は現行の [infra](../infra) とアプリ設定に基づくデプロイ済み構成です。Azure Maps、Key Vault、Azure AI Search、Private Endpoint は将来拡張候補ですが、この Bicep ではまだ作成しません。

### 現行の防御と品質ゲート

匿名ブラウザ利用は維持しつつ、API はリクエスト本文サイズ、送信元単位のレート制限、SSE 同時接続数を制限します。API の応答には request ID と基本的なセキュリティヘッダーを付与し、Web の Nginx は SSE のバッファリングを無効化します。入力は Prompt Injection と旅行相談の対象範囲を検査し、Foundry の structured output は列挙値、数値範囲、自由文字列の件数・長さを Pydantic で検証します。

Cosmos DB と Foundry への接続は、クラウドでは Container Apps に割り当てた user-assigned managed identity を使用します。Foundry のローカルキー認証無効化と RBAC は既存どおり維持し、ログでは PII と bearer/API token 形式の値をマスクします。利用者単位の認証・Cosmos 認可、および Private Endpoint は匿名利用やネットワーク設計を変更するため、別フェーズの検討事項です。

CI では API の lint・pytest・依存脆弱性監査、Web の lint・Vitest・build・production dependency 監査、Bicep の build・lint を実行します。Dependabot は Python、npm、Docker、GitHub Actions の更新を追跡します。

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