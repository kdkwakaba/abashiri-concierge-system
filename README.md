# Abashiri Concierge System

網走の観光客、再訪者、地域住民向けに、制約を満たす旅程を提案するアプリケーションです。現在は Phase 0 として、API、Web、Azure デプロイ基盤を整備しています。

## Prerequisites

- Python 3.11 以上
- Node.js 22 LTS 以上
- Azure CLI、Azure Developer CLI、Bicep（Azure 検証・デプロイ時）

Container Apps へのデプロイは GitHub-hosted Linux runner が `linux/amd64` イメージをビルドするため、開発PCのDocker Desktopは必須ではありません。ローカルでコンテナを実行する場合だけDocker Desktop等のDocker実行環境が必要です。

## Local development

API は次で起動します。

```powershell
python -m pip install --requirement .\apps\api\requirements-dev.txt
python -m pip install --no-deps -e .\apps\api
python -m uvicorn abashiri.main:app --app-dir .\apps\api\src --reload
```

`http://localhost:8000/healthz` と `http://localhost:8000/readyz` は、Phase 0 の稼働確認エンドポイントです。

Web は別のターミナルで起動します。

```powershell
Set-Location .\apps\web
npm install
npm run dev
```

## Quality checks

```powershell
python -m ruff check apps/api
python -m pytest apps/api/tests
Set-Location .\apps\web
npm run lint
npm test
npm run build
```

## Configuration and Azure

`.env.example` を基にローカル環境変数を設定します。秘密値をリポジトリやブラウザへ置かず、Azure では Container Apps の user-assigned managed identity と Key Vault を使用します。

`infra/main.bicep` は環境ごとにContainer Apps、Container Registry、Foundry アカウント、Maps、Cosmos DB、Key Vault、Application Insights、Log Analytics、Storage Account を作成します。`infra/dev.bicepparam`、`infra/staging.bicepparam`、`infra/prod.bicepparam`は、各環境のスケール、保持期間、ACR SKUなどの非シークレット設定を管理します。

```powershell
az bicep build --file infra/main.bicep
az deployment group what-if --resource-group <resource-group> --template-file infra/main.bicep --parameters @infra/dev.bicepparam
```

### Azure Developer CLI environments

`dev`、`staging`、`prod`はそれぞれ別のリソースグループとAzureリソース群を使用します。`.azure/`はローカル状態のためGitへ追加しません。

```powershell
azd env new dev
azd env set AZURE_LOCATION japaneast
azd env set AZURE_RESOURCE_GROUP rg-abashiri-dev
azd env set AZURE_SUBSCRIPTION_ID <subscription-id>
azd provision
```

`staging`および`prod`も同じ手順で環境名とリソースグループを変えて作成します。初回の環境作成はGitHub Actionsの`Bootstrap environment`ワークフローからも実行できます。

### Shared images and continuous deployment

ベースイメージは環境別ACRではなく、共有ACRだけで管理します。共有ACRは一度だけ作成します。

```powershell
az deployment group create --resource-group <shared-resource-group> --template-file infra/shared-base-images.bicep --parameters registryName=<globally-unique-registry-name>
```

GitHubリポジトリVariablesに`AZURE_CLIENT_ID`、`AZURE_TENANT_ID`、`AZURE_SUBSCRIPTION_ID`、共有ACR名の`AZURE_SHARED_BASE_IMAGES_REGISTRY`を設定した後、`Publish shared base images`ワークフローでPython、Node、Nginxのバージョン固定済みベースイメージを取り込みます。GitHub ActionsのOIDC IDには共有ACRへの`AcrPull`、各環境ACRへの`AcrPush`と環境リソースグループへのデプロイ権限が必要です。

`azd pipeline config`でGitHub OIDCのパイプライン認証を構成できます。既存のワークフローでは`main`へのマージ時に`dev`だけをデプロイします。各ビルドはGit SHAタグと`linux/amd64`を使用するため、開発PCのOSアーキテクチャやDocker Desktopに依存しません。staging/prodは初期作成のみで、自動昇格は意図的に含めていません。

デプロイ前に、対象リージョンでFoundryモデルとAzure Mapsの利用可否を確認します。アプリ用イメージは環境別ACRへ公開され、Bicepの`apiImage`と`webImage`には不変のSHAタグが指定されます。

## Demo and operations

Phase 5 では、カタログを固定データで動かす `DEMO_MODE=cached` を既定にしています。デモ手順は [doc/demo-runbook.md](doc/demo-runbook.md)、カタログの出典・TTL・ログの取り扱いは [doc/data-governance.md](doc/data-governance.md) を参照してください。

カタログは次で検証できます。

```powershell
python .\apps\api\scripts\validate_catalog.py
```