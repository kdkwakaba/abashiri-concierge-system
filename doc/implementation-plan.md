# 実装計画とテスト計画

## 1. 実装順序

実装は、外部サービスや LLM がなくても正しく検証できる決定的な旅程コアから開始する。次に単一 Concierge と UI を作り、専門エージェント、実データ、品質・運用を順番に加える。

## 2. Phase 0: 基盤と技術決定

**目的:** 再現可能な開発・デプロイ基盤、環境変数、品質ゲートを整備する。

| 区分 | 対象 |
| --- | --- |
| 新規作成 | `pyproject.toml`、`apps/api/pyproject.toml`、`apps/web/package.json`、API/Web の Dockerfile、`.env.example`、`azure.yaml`、`infra/main.bicep`、`infra/modules/*.bicep`、`.github/workflows/ci.yml` |
| 更新 | [README.md](../README.md)、[architecture.md](architecture.md) |
| 実装内容 | Python 3.11、Node LTS、lint、test、build、Container Apps、Foundry、Maps、Cosmos、Key Vault、Insights の Bicep、環境変数名、RBAC、ローカル起動とデモ手順。Azure AI Search はプロビジョニングしない |
| 依存関係 | Azure サブスクリプション、対象リージョンでの Foundry、モデル、Maps の利用可否、デプロイ権限 |
| テスト | 空の API と Web のローカル build、Bicep lint と what-if、CI の lint/test/build |
| 完了条件 | シークレットを追跡せず、空のアプリがローカルで build でき、IaC の検証が通る |
| リスク | リージョン提供差、RBAC 伝播遅延、初期 Azure コスト |

## 3. Phase 1: 決定的コアとモックデータ

**目的:** LLM や外部 API を使わずに、制約を守る旅程エンジンを完成させる。

| 区分 | 対象 |
| --- | --- |
| 新規作成 | `apps/api/src/abashiri/domain/models.py`、`constraints.py`、`scoring.py`、`planning/itinerary_planner.py`、`providers/contracts.py`、`providers/mock_*.py`、`data/seed/*.json`、`tests/unit/**/*.py`、`tests/fixtures/*.json` |
| 実装内容 | ドメインモデル、ハード・ソフト制約、モード別重み、時刻計算、候補除外、旅程、再計画差分、出典・鮮度付きモックカタログ |
| 依存関係 | Phase 0 |
| テスト | 営業時間境界、終了時刻、予算、訪問済み、食事制約、移動、スコア、除外理由、差分、鮮度判定 |
| 完了条件 | 主要ユースケースの計算部分が決定的テストで通り、違反候補が確定旅程に含まれない |
| リスク | デモデータの事実性。全レコードを公式一次ソースと取得日でレビューする |

## 4. Phase 2: 単一 Concierge と基本 UI

**目的:** 自然言語入力から構造化条件を得て、モックデータで旅程を表示する最短デモを作る。

| 区分 | 対象 |
| --- | --- |
| 新規作成 | `agents/concierge.py`、`services/trip_service.py`、`api/routes/conversations.py`、`api/sse.py`、`apps/web/src/features/conversation/*`、`apps/web/src/features/itinerary/*`、`tests/integration/test_conversations.py` |
| 実装内容 | Foundry モデルによる構造抽出、最小質問、既定値の表示、SSE、タイムライン、出典、選定・除外理由 |
| 依存関係 | Phase 1、Foundry Project とモデル |
| テスト | 初訪問・車なし・3時間の会話、SSE の進捗、構造化出力の検証、未確認情報の表示、CoT 非表示 |
| 完了条件 | デモ入力から時刻付きプランと代替案を表示できる |
| リスク | Structured Outputs は Foundry Agent Service の機能制約があるため、条件抽出は直接のモデル呼出しにし、Agent Framework はエージェント実行に用いる |

## 5. Phase 3: 専門エージェントと部分再計画

**目的:** 4 専門エージェントを責務分離し、必要な処理だけを実行して安全に再計画する。

| 区分 | 対象 |
| --- | --- |
| 新規作成 | `agents/local_guide.py`、`mobility.py`、`weather_safety.py`、`food.py`、`orchestration/router.py`、`orchestration/replanner.py`、`planning/validator.py`、`apps/web/src/features/replanning/*`、`tests/integration/test_orchestration.py` |
| 実装内容 | `AgentRecommendation` 契約、呼出しルール、公開進捗、並列タスク、既存条件の保持、差分、失敗時フォールバック |
| 依存関係 | Phase 2 |
| テスト | 雨天・食事制約で必要なエージェントだけを呼ぶこと、無関係な旅程を保持すること、再検証済み差分を返すこと |
| 完了条件 | 雨天と生もの回避の再計画を UI で表示できる |
| リスク | 不要な LLM 呼出し。Router の選択ルールをテストし、デモモードはキャッシュに固定する |

## 6. Phase 4: 実データ Provider と Azure 永続化

**目的:** 構造化観光カタログ、Azure Maps、Cosmos DB を Provider 契約どおり接続し、情報鮮度を保つ。

| 区分 | 対象 |
| --- | --- |
| 新規作成 | `providers/catalog.py`、`azure_maps.py`、`cosmos_plan_store.py`、`cached.py`、`scripts/validate_catalog.py`、`infra/modules/cosmos.bicep`、`maps.bicep`、`tests/integration/azure/*.py` |
| 更新 | `providers/factory.py`、設定、Bicep、[README.md](../README.md) |
| 実装内容 | カタログの全文・属性検索、シードデータ検証、Maps の route/weather/search、TTL キャッシュ、Cosmos 会話保存、出典・取得時刻・要確認の統一。Azure AI Search は導入しない |
| 依存関係 | Phase 1 から 3、Azure リソースと権限 |
| テスト | カタログ検索、実 Azure 環境での経路・天候・保存と、各 Provider の失敗時縮退 |
| 完了条件 | 構造化カタログと実データで根拠と鮮度を返し、障害時にキャッシュまたは安全な縮退を選ぶ |
| リスク | Azure Maps の公共交通・営業情報カバレッジ。公式時刻表・施設情報の Adapter と確認状態で補う |

## 7. Phase 5: UX、品質、可観測性

**目的:** デモと運用での障害を早期に把握し、再現性を高める。

| 区分 | 対象 |
| --- | --- |
| 新規作成 | `observability.py`、`resilience.py`、`tests/evaluations/cases/*.yaml`、`tests/evaluations/run_foundry_eval.py`、`apps/web/e2e/*.spec.ts`、`doc/demo-runbook.md`、`doc/data-governance.md` |
| 更新 | API、Web、Bicep、CI、[README.md](../README.md) |
| 実装内容 | OpenTelemetry、PII マスキング、timeout/retry/circuit breaker、Playwright、AI 評価、カタログ検索の品質評価、GitHub Actions 品質ゲート、デモモード切替、障害時 Runbook |
| 依存関係 | Phase 4 |
| テスト | 10 E2E、API・Maps・Foundry の障害注入、AI 評価 |
| 完了条件 | 主要 E2E と評価が通り、外部障害があってもデモ台本の最低限の結果を表示できる |
| リスク | AI 評価のコストと非決定性。固定 fixture 評価を CI 必須、Foundry 評価は夜間または手動にする |

## 8. テスト戦略

### 単体テスト

- Pydantic モデル、ユーザー条件正規化、ハード制約、営業時間境界、旅程時間計算、スコアリング、候補除外、再計画差分、鮮度判定、ツール入力検証。
- モデルと外部 Provider は固定 fixture に置き換え、決定的に実行する。

### 統合テスト

- FastAPI と SSE、Concierge のルーティング、並列実行、部分再計画。
- mock、cached、Azure Provider の契約テスト。
- Cosmos、カタログ検索、Azure Maps、timeout、retry、circuit breaker、OpenTelemetry 属性。
- Azure 結合テストはテスト環境の設定がある場合だけ実行する。

### E2E テスト

Playwright で次を検証する。

1. 初訪問、車なし、3時間。
2. 地域住民、定番除外、半日。
3. 再訪者、訪問済みスポットあり。
4. 雨天への再計画。
5. 食事制約による再計画。
6. 予算超過候補の除外。
7. 営業時間外候補の除外。
8. 移動時間上、実現不可能な候補の除外。
9. 外部 API の一部失敗。
10. 情報未確認時の「要確認」表示。

### AI 評価

`tests/evaluations/cases/*.yaml` に、入力、固定ツール応答、必須条件、禁止条件、期待スロット、期待出典を保存する。

- 制約遵守は決定的テストで 100% を必須とする。
- Foundry の rubric evaluator で、地域性、初訪問適性、再発見性、根拠、不確実性、不要質問、再計画一貫性を測る。
- 初期リリースの目安は、制約違反 0 件、根拠・不確実性・再計画の各 Pass 率 85% 以上とする。実測後に閾値を見直す。

## 9. デモ計画

### 最初のデモ到達点

Phase 1 と Phase 2 をモックモードで完成させる。次の入力から、進捗、時刻付き旅程、理由、出典、代替案を表示する。

> 今、網走駅にいます。18時までに駅へ戻りたいです。車はありません。網走らしい景色と食事を楽しみたいです。

Phase 3 で次を追加する。

- 「雨が降ってきました。屋内中心にしてください」による差分再計画。
- 「生ものが苦手です」による食事候補と時間の再評価。
- 「網走には住んでいます。定番以外で、週末に半日楽しめる案をください」による地域再発見プラン。

### デモ失敗を防ぐ対策

- `DEMO_MODE=cached` を設け、固定日時とキャッシュ済みのツール応答を使用する。
- 実演前に `readyz`、外部 Provider、モデル、Search、Maps の状態を確認する。
- ローカルコンテナを事前に起動してウォームアップする。
- デモシナリオの Playwright スモークテストを実演前に実行する。
- API、Maps、Foundry の各障害を注入するテストを用意し、モックへの切替を確認する。
- 画面上に情報取得日と「要確認」を表示する。

## 10. 最初のコミット

最初のコミットには Phase 0 の最小限だけを含める。

- Python と Web のスキャフォールド。
- Bicep の骨格。
- CI の lint、test、build。
- `.env.example`。
- README の環境構築・デモ手順の骨格。
- この設計文書。

機能を装った空のエージェント実装は入れない。

## 11. 実装開始前の確認事項

1. 対象 Azure リージョンで Foundry の希望モデル、Agent Framework hosted agents、Azure Maps Route/Weather が利用可能か。Azure AI Search は MVP では不要とする。
2. 網走周辺の公共交通に対する Azure Maps のルート品質。十分でなければ公式時刻表 Adapter を追加し、MVP の対象を徒歩、車、タクシー推定に明示的に限定する。
3. 観光、施設、店舗データの収集許諾、再配布条件、更新責任者、営業時間・臨時休業の確認頻度。
4. 公開デモか限定アクセスか。公開する場合は Container Apps 認証、レート制限、利用規約、プライバシー表示を Phase 0 から含める。
5. Azure 予算上限、サブスクリプション、リソース命名、Foundry Project Manager、Container Apps 展開、Key Vault 管理の RBAC 分掌。
6. 代表質問を用いて、カタログ検索の候補漏れ、上位候補の適合率、制約違反候補の混入率、レイテンシを測定する。結果が導入基準を超えた場合だけ、後続フェーズで Azure AI Search を検討する。