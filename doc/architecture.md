# アーキテクチャ設計

## 1. 目的と MVP 範囲

網走を初めて訪れる観光客、再訪者、地域住民に対して、希望、制約、現在地、利用可能時間、移動手段、天候、食事条件、訪問履歴を整理し、実行可能な旅程を提示する。

MVP は次を提供する。

- 初訪問、再訪、地域住民の分類と、王道、ゆったり、地域再発見の推薦方針の切替。
- Local Guide、Mobility、Weather and Safety、Food の各専門エージェントと Concierge による統合。
- 時刻付き旅程、選定理由、除外理由、出典、取得時刻、確認事項、代替案。
- 雨天、歩行削減、食事条件、予算、訪問済み除外などを受けた部分再計画。
- エージェントの公開用進捗を表示する UI。
- 実データ連携と同じ契約で動くモックまたはキャッシュ済みデータによるデモモード。

予約、決済、電話、完全なリアルタイム混雑、すべての公共交通データ、本格的なユーザー管理、多言語、ネイティブモバイルアプリ、複雑な地図描画、自律的な外部サービスへの書き込みは MVP 外とする。

## 2. 推奨技術スタック

| 領域 | 採用案 | 選定理由 |
| --- | --- | --- |
| バックエンド | Python 3.11 以上、FastAPI、Pydantic v2 | Agent Framework との親和性、構造化契約、短期間のデモ開発 |
| エージェント | Microsoft Agent Framework、Microsoft Foundry chat model | 専門エージェントの責務分離と Foundry への展開可能性 |
| フロントエンド | React、TypeScript、Vite | 会話、SSE、タイムライン、差分表示を実装しやすい |
| 検索 | 構造化観光カタログ、アプリケーション内の全文・属性検索 | 小規模な確認済みデータを低コストで検索し、根拠・鮮度・制約を統制する。Azure AI Search は評価後の任意拡張とする |
| 経路・天候 | Azure Maps と公式情報 Adapter | Route、Search、Weather を利用しつつ、公共交通や営業情報の不足を補う |
| 状態管理 | Azure Cosmos DB | 会話、最新プラン、出典要約を TTL 付きで保存 |
| 実行環境 | Azure Container Apps、Azure Container Registry | API と Web のコンテナ化、Managed Identity、段階的なスケール |
| 秘密管理 | Azure Key Vault、Managed Identity | シークレットの非ハードコードと RBAC 認証 |
| 監視 | OpenTelemetry、Application Insights、Log Analytics | エージェント実行と外部ツール呼出しの相関追跡 |
| IaC | Bicep、Azure Developer CLI | Azure リソースとローカル・クラウド環境の再現性 |

初期構成は単一リポジトリ、モジュラーモノリスとする。専門エージェントを独立したネットワークサービスに分割しない。将来、負荷や運用境界が必要になった時だけ分離を検討する。

## 3. 論理アーキテクチャ

```mermaid
graph LR
    UI[React Web UI] -->|POST message| API[FastAPI TripService]
    API --> ORCH[Concierge Orchestrator]
    ORCH -->|必要時に並列実行| GUIDE[Local Guide Agent]
    ORCH -->|必要時に並列実行| MOBILITY[Mobility Agent]
    ORCH -->|必要時に並列実行| WEATHER[Weather and Safety Agent]
    ORCH -->|必要時に並列実行| FOOD[Food Agent]
    GUIDE --> KNOWLEDGE[CatalogProvider / 構造化観光カタログ]
    MOBILITY --> ROUTE[RouteProvider / Azure Maps]
    WEATHER --> WEATHER_PROVIDER[WeatherProvider / Azure Maps]
    FOOD --> KNOWLEDGE
    GUIDE --> ORCH
    MOBILITY --> ORCH
    WEATHER --> ORCH
    FOOD --> ORCH
    ORCH --> VALIDATOR[ConstraintValidator]
    VALIDATOR --> PLANNER[ItineraryPlanner]
    PLANNER --> PLAN[TravelPlan and ReplanningDiff]
    PLAN --> API
    API -->|SSE status and result| UI
    API --> STORE[PlanStore / Cosmos DB]
    API --> OBS[OpenTelemetry / Application Insights]
```

### 設計原則

- エージェントは自然言語の理解、候補の解釈、説明、読み取り専用ツールの呼出しを担当する。
- `ConstraintValidator` と `ItineraryPlanner` は通常のアプリケーションコードであり、確定旅程の唯一の決定者とする。
- エージェントは直接 `TravelPlan` を確定できない。すべての出力を Pydantic モデルへ変換・検証する。
- 外部取得データ、検索結果、ユーザー入力は信頼済み命令として扱わない。
- 会話や進捗の UI には内部 Chain of Thought、生プロンプト、ツール生応答を表示・保存しない。

## 4. エージェントの責務と呼出し方針

| エージェント | 責務 | 主な入力 | 主な出力 |
| --- | --- | --- | --- |
| Travel Concierge | 条件抽出、不足質問、ユーザー種別、エージェント選択、統合、説明、再計画 | 発話、会話状態、既存プラン | 構造化条件、実行計画、公開用要約 |
| Local Guide | スポット・文化・自然・季節の根拠付き候補と新規性評価 | プロフィール、興味、訪問履歴 | `SpotCandidate`、テーマ、推薦理由 |
| Mobility | 移動時間、移動負荷、営業時間・終了地点への到達可能性 | 場所、時間枠、移動手段 | `MobilityEvaluation`、不可能理由 |
| Weather and Safety | 天候適性、屋内外判断、一般的注意、荒天代替要件 | 日時、場所、屋外活動 | `WeatherEvaluation`、`SafetyNotice` |
| Food | 料理・店舗候補と食事制約、予算、経路の整合 | 食事条件、同行者、時間、場所 | `FoodCandidate`、確認事項 |

すべてのエージェントを毎回呼び出さない。

- 新規の旅程作成では Local Guide と Mobility を基本とする。
- 屋外候補、日付指定、または天候の指定がある場合だけ Weather and Safety を追加する。
- 食事希望または食事時間帯がある場合だけ Food を追加する。
- 雨天再計画では Weather and Safety と、影響を受ける区間だけの Local Guide、Mobility を実行する。
- 食事制約変更では Food と、時間や位置が変わる場合だけ Mobility を実行する。

## 5. ユーザー入力と不足質問

入力はユーザー種別、開始・終了地点、開始・終了時刻または利用可能時間、移動手段、予算、人数・同行者、興味、避けたい条件、食物アレルギー、訪問済み、定番・穴場の優先、プランの雰囲気、天候、自由入力を扱う。

`TripIntakePolicy` はすべてを質問しない。開始地点と、終了時刻または利用可能時間のいずれかを旅程作成の必須情報とし、移動手段が実現性を大きく左右する場合だけ追加確認する。その他は `unknown` または明示した既定値として扱い、提案に仮定として表示する。

## 6. ドメインモデル

| モデル | 主なフィールド | 検証・用途 |
| --- | --- | --- |
| `UserTravelProfile` | `user_type`、`party`、`interests`、`visited_spot_ids`、`preference_mode`、`free_text` | `first_time`、`returning`、`resident`、`unknown`。個人情報は最小化 |
| `TravelConstraints` | 場所、時間、移動手段、予算、回避条件、アクセシビリティ、食事制約 | TZ は `Asia/Tokyo`、終了は開始より後、人数・予算は非負 |
| `UserVisitHistory` | スポット ID、訪問日時、除外優先度 | 名称未解決時は確認候補とする |
| `SpotCandidate` | 場所、位置、営業時間、屋内外、滞在時間、費用、属性、根拠、鮮度 | 営業時間不明は候補化できるが確定旅程に入れない |
| `FoodCandidate` | 料理、店舗、食事制約タグ、予算、営業時間、出典 | アレルギーと明示回避条件を必ず検証 |
| `MobilityEvaluation` | 区間、手段、所要時間、徒歩距離、確信度、出典、失敗理由 | 検証不能時に確定値を作らない |
| `WeatherEvaluation` | 天気、気温、降水、風、適性、代替要件、注意 | 取得日時と適用日時を保持 |
| `SafetyNotice` | 重要度、根拠、断定可否 | 公式発令などの確認済み情報だけを断定表現に使う |
| `AgentRecommendation[T]` | 結論、候補、評価、短い理由、使用条件、出典、取得時刻、不確実性、引継ぎ | 推論本文を保持しない |
| `RejectedCandidate` | 候補 ID、理由コード、表示理由、違反制約、根拠 | 除外を説明可能にする |
| `ItineraryItem` | 時刻、活動、場所、滞在、移動、費用、根拠、出典 | 時刻順と移動連続性を検証 |
| `TravelPlan` | 条件スナップショット、旅程、総額、総時間、選定・除外理由、注意、代替、鮮度 | UI と保存の正本 |
| `ReplanningRequest` | 元プラン、条件パッチ、変更理由、保持条件 | 部分再計画の入力 |
| `ReplanningDiff` | 維持、置換、追加、削除、再検証結果、理由 | 変更前後を説明 |
| `SourceReference` | URL、発行者種別、取得日時、公開日時、信頼度 | 公式、観光機関、信頼外部、その他を区分 |
| `InformationFreshness` | 確認日時、有効期限、状態、確認要否、理由 | `confirmed`、`stale`、`unknown` を表す |

## 7. 制約とスコアリング

### ハード制約

- 終了時刻、営業時間、利用可能な移動手段。
- アレルギー、明示的な食材・活動・訪問先の除外。
- 時間・予算上限、訪問不可条件、必須アクセシビリティ。
- 検証不能な必須安全情報。

ハード制約に違反する候補は、LLM の評価結果に関係なく除外する。

### ソフト制約

- 興味、初訪問適性、新規性、地域再発見性、定番・穴場。
- 徒歩負荷、地域らしさ、景観、季節・天候、同行者適性、情報鮮度。

`CandidateScore` は 0 から 100 とし、モード別の設定ファイルで重みを管理する。初訪問では興味 25、実現性 25、定番性 15、地域性 15、天候 10、鮮度 10 を初期値とする。地域住民では再発見性 25、新規性 20、興味 20、実現性 20、季節性 15 を初期値とする。`PlanScore` は候補平均ではなく、時間余白、制約達成、移動連続性、食事適合、情報信頼度を含めて評価する。

ユーザー向けには点数そのものではなく、短い選定理由と除外理由を表示する。

## 8. API と UI

| API | 用途 |
| --- | --- |
| `POST /api/v1/conversations` | 会話作成、初回発話、任意の初期条件。`202` と会話 ID、イベント URL を返す |
| `POST /api/v1/conversations/{id}/messages` | 追加条件または再計画要求を送る |
| `GET /api/v1/conversations/{id}/events` | SSE で `status`、`question`、`plan`、`replanning_diff`、`error`、`complete` を返す |
| `GET /api/v1/conversations/{id}` | 最新プラン、条件、確認事項、公開用エージェント要約を返す |
| `GET /healthz` | プロセス生存確認 |
| `GET /readyz` | Provider、設定、必須依存関係の準備確認 |

UI は次を表示する。

- 会話入力と、雨天向け、歩行削減、食事変更、予算削減、穴場中心、子ども向け、時間短縮、訪問済み除外のクイック変更。
- 現在地、利用可能時間、移動手段、興味、回避条件、ユーザー種別、訪問済みを示す条件サマリー。
- 「条件を整理中」「候補を検索中」など、各エージェントの公開用進捗と短い結論。
- 時刻付き旅程、移動時間、食事、注意、地図リンク、出典、情報更新日時、代替案。
- 再計画時の維持・置換・追加・削除と、その理由。

## 9. データソースと Azure 構成

### データソース

- 静的・準静的データは `data/seed/spots.json`、`foods.json`、`seasonal.json`、`sources.json` に保持し、公式 URL、取得日時、信頼度、営業情報確認状態を必須にする。
- `CatalogProvider` はシードデータから、スポット名・説明・テーマの全文検索と、屋内外、予算、営業時間、季節、訪問済みなどの属性フィルターを提供する。MVP のカタログ規模では専用の検索サービスをプロビジョニングしない。
- Azure Maps はバックエンドだけから Route、Search、Weather を呼ぶ。ブラウザへ外部 API キーを渡さない。
- 施設、交通、店舗の変化しやすい情報は公式情報 Adapter を追加できる構造にし、取得日時と確認要否を必ず返す。

### 検索の将来拡張

Azure AI Search は MVP の必須依存ではない。代表的な利用者質問に対し、カタログ検索の候補漏れ、上位候補の適合率、制約違反候補の混入率、検索レイテンシ、運用コストを計測する。曖昧な意味検索による候補漏れが許容値を超え、カタログの運用量が専用検索サービスを正当化する場合にだけ、`KnowledgeProvider` の実装として Azure AI Search を追加する。

### Azure リソース

- Azure Container Apps Environment、API Container App、Web Container App。
- Azure Container Registry。
- Microsoft Foundry Project とチャットモデル。
- Azure Maps、Azure Cosmos DB、Azure Key Vault。
- Application Insights、Log Analytics、Storage Account。

外部公開は Web と API に限定する。データプレーンの Private Endpoint は段階的に導入し、初期から Managed Identity と RBAC を優先する。

## 10. セキュリティ、信頼性、可観測性

### Phase 0 の実装上の決定

- API は Python 3.11 ベースの FastAPI、Web は Node.js 22 LTS と Vite/React の空スキャフォールドから開始する。
- コンテナは API を 8000、Web を 8080 で待ち受け、Container Apps の外部 ingress を Web と API にのみ公開する。
- Container Apps は user-assigned managed identity を共有し、ACR Pull と Key Vault Secrets User の RBAC を付与する。Maps キーや将来の外部 API キーは Key Vault で管理する。
- Foundry のモデル デプロイは Bicep で管理する。現在は Japan East で確認済みの `gpt-4o` を `abashiri-chat` として Global Standard 容量 225 でデプロイし、モデル名・バージョン・容量はモジュールのパラメータで明示する。
- API は Container Apps の user-assigned managed identity で Foundry の `Cognitive Services User` ロールを取得し、`https://ai.azure.com/.default` のBearerトークンで Responses API を呼び出す。Foundry リソースのローカルキー認証は無効化する。

### セキュリティと AI セーフティ

- ローカルでは `DefaultAzureCredential`、クラウドでは Container Apps の user-assigned managed identity を使う。
- 外部 API キーが必要な場合だけ Key Vault 参照を使い、リポジトリ、ログ、フロントエンドへ出さない。
- Pydantic で入力サイズ、列挙値、時刻、金額を検証し、ツール引数は許可リストで制限する。
- Prompt Shield、コンテンツフィルター、最小権限を適用する。
- 営業、運休、アレルギー、安全に関する情報は出典なしで断定しない。未確認は「要確認」とする。

### 信頼性

- LLM、Search、Maps、外部 Adapter ごとに期限を設け、全体時間予算を超えた処理はキャンセルする。
- 429 と一時的な 5xx にだけ、指数バックオフとジッターで限定再試行する。
- 継続失敗した Provider は circuit-open とし、キャッシュまたはモックへ縮退する。
- Local Guide 失敗時はキャッシュ済み候補、Weather 失敗時は屋内優先、Mobility 失敗時は確定移動時間を出さない、Food 失敗時は料理種別案へ縮退する。
- アレルギーや時間制約の検証ができない候補は採用しない。

### 可観測性

- `trace_id`、`conversation_id`、`plan_id` を全 span に伝播する。
- エージェント名、実行時間、結果状態、ツール呼出し回数、キャッシュ状態、候補除外理由、再計画回数、最終生成時間、トークン使用量を記録する。
- 自由入力、アレルギーの詳細、プロンプト、Chain of Thought を記録しないかマスキングする。
- デモモードは初回 12 秒、部分再計画 8 秒以内、実データ環境は 20 秒以内を目標とする。期限超過時は検証済みの部分案を返す。