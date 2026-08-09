# 網走 AI 観光コンシェルジュ設計書

このディレクトリは、北海道網走市を題材とする Microsoft Foundry ベースの AI 観光コンシェルジュの実装前設計を保持します。

## 文書一覧

| 文書 | 内容 |
| --- | --- |
| [architecture.md](architecture.md) | 要件、アーキテクチャ、エージェント責務、ドメイン契約、API、データ、Azure、セキュリティ、可観測性 |
| [implementation-plan.md](implementation-plan.md) | 段階的な実装手順、フェーズごとの変更ファイル、テスト、完了条件、デモ計画、リスク |

## 設計方針

- 単なる観光検索チャットボットではなく、条件を構造化して実行可能な旅程を作成する。
- Microsoft Agent Framework を用いる Concierge と 4 専門エージェントを、初期はモジュラーモノリスとして実装する。
- LLM は条件抽出、候補の解釈、説明に使い、営業時間、時間、予算、移動、アレルギーなどの制約判定は決定的なコードで行う。
- 外部情報には出典と取得時刻を付与し、確認できない情報を事実として生成しない。
- デモでは外部サービス障害に備え、実サービスと同じ契約のモックまたはキャッシュ済み Provider を使用できるようにする。

## 現リポジトリの前提

現時点ではアプリケーションコード、パッケージ定義、テスト、CI/CD、Infrastructure as Code は未作成です。既存の [README.md](../README.md) はタイトルのみで、`.github/skills/` に Microsoft Foundry と Azure サービスの参照スキルが置かれています。

実装時は、リポジトリ内の Foundry、Azure Maps、Container Apps、Azure Monitor の各スキルを参照します。Azure AI Search は、カタログ検索の評価結果が導入基準を満たした後にだけ検討します。