# 網走 AI 観光コンシェルジュ設計書

このディレクトリは、北海道網走市を題材とする AI 観光コンシェルジュの設計、運用、データ取り扱いの文書を保持します。

## 文書一覧

| 文書 | 内容 |
| --- | --- |
| [system-overview.md](system-overview.md) | 実装済みコンポーネント、Azure 構成、デプロイフローの概要図 |
| [architecture.md](architecture.md) | 要件、アーキテクチャ、エージェント責務、ドメイン契約、API、データ、Azure、セキュリティ、可観測性 |
| [agent-flow.md](agent-flow.md) | 実装済みの Agent Framework、旅程生成、レビュー、再計画の処理フロー |
| [implementation-plan.md](implementation-plan.md) | 段階的な実装手順、フェーズごとの変更ファイル、テスト、完了条件、デモ計画、リスク |

## 設計方針

- 単なる観光検索チャットボットではなく、条件を構造化して実行可能な旅程を作成する。
- Microsoft Agent Framework を用いる Concierge と 4 専門エージェントを、初期はモジュラーモノリスとして実装する。
- LLM は条件抽出、候補の解釈、説明に使い、営業時間、時間、予算、移動、アレルギーなどの制約判定は決定的なコードで行う。
- 外部情報には出典と取得時刻を付与し、確認できない情報を事実として生成しない。
- デモでは外部サービス障害に備え、実サービスと同じ契約のモックまたはキャッシュ済み Provider を使用できるようにする。

## 現在の実装

アプリケーションコード、単体・統合・E2E テスト、Bicep、Azure Developer CLI 定義は実装済みです。Concierge は Foundry が構成されている場合に Microsoft Agent Framework で構造化抽出を実行し、未構成時は規則ベースの抽出へ縮退します。旅程の確定、制約検証、再計画差分は決定的なアプリケーションコードが担当します。

[implementation-plan.md](implementation-plan.md) は実装当初の計画と設計上の判断を残す履歴文書です。現在のセットアップとデプロイ手順は [README.md](../README.md) を正とします。