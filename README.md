# Abashiri Concierge System

網走の観光客、再訪者、地域住民向けに、時間、移動、予算、食事の制約を満たす旅程を提案するアプリケーションです。Foundry の構造化条件抽出と、決定的な旅程生成・レビュー・再計画を組み合わせています。

## 主な機能

- Microsoft Agent Framework による Foundry の構造化条件抽出と、未設定時の規則ベース抽出
- カタログ、営業時間、移動時間、予算、食事制約を使う旅程生成とレビュー
- 既存の立ち寄り先と変更対象外の食事を保持する再計画と、場所・時刻の変更差分
- 複数の観光地・食事条件を1回の再計画で反映する部分変更
- 食事名の表記ゆれやスポット名の略称に対応した条件指定と、GTFS-JP による公共交通の時刻表評価
- PDF ダウンロードと、再計画入力欄へ移動する「旅程を調整する」操作
- Cosmos DB が構成されている場合の旅程保存と、未構成時のメモリ保存への縮退

## Planning and replanning rules

- 再計画では、変更対象として指定された観光地だけを外し、それ以外の観光地の訪問順を可能な限り維持します。複数の観光地を1つのメッセージで指定した場合も、それぞれを変更対象として扱います。
- 観光地名や店名は正式名称でなくても、曖昧さがない略称・部分名で照合できます。複数の候補に当てはまる入力は誤変更を防ぐため自動特定しません。
- 食事の変更は指定されたランチまたは夕食の枠だけに適用します。変更を指定していない食事枠は、店舗と時間を可能な限り保持します。観光地だけを変更する場合も食事は変更しません。
- 複数の変更条件（例: 観光地の差し替えと夕食の変更）は同時に反映します。条件の一部を満たせない場合は、緩和したことを明示して代替案を表示します。
- 「海鮮以外」「生ものは避ける」などの否定表現は回避条件として扱い、希望条件と矛盾しないようにします。
- 体験スポットは、興味欄で「体験」を選択した場合だけ候補になります。営業時間や受付時間を取得できない体験は提案せず、取得できる場合も掲載された時間と所要時間に合う枠だけに配置します。
- 食事枠にはランチ営業をしていないバーなどを配置しません。お菓子・スイーツ・デザート専門店は食事枠から外し、通常の立ち寄り先として扱います。夕食には軽食やデザート中心の店舗を配置しません。
- 1つの旅程に同じ系統のアクティビティを重複して配置しないようにします。代替候補がない場合は、利用可能な候補を優先します。

## Prerequisites

- Python 3.11 以上
- Node.js 24 以上
- Azure CLI、Azure Developer CLI、Bicep（Azure 検証・デプロイ時）

Container Apps へのデプロイは GitHub-hosted Linux runner が `linux/amd64` イメージをビルドするため、開発PCのDocker Desktopは必須ではありません。ローカルでコンテナを実行する場合だけDocker Desktop等のDocker実行環境が必要です。

## Local development

API は次で起動します。

```powershell
python -m pip install --requirement .\apps\api\requirements-dev.txt
python -m pip install --no-deps -e .\apps\api
python -m uvicorn abashiri.main:app --app-dir .\apps\api\src --reload
```

`http://localhost:8000/healthz` と `http://localhost:8000/readyz` は稼働確認エンドポイントです。

Web は別のターミナルで起動します。

```powershell
Set-Location .\apps\web
npm ci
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

`.env.example` を基にローカル環境変数を設定します。秘密値をリポジトリやブラウザへ置かず、Azure では Container Apps の user-assigned managed identity を使用します。`AZURE_FOUNDRY_ENDPOINT` と `AZURE_FOUNDRY_MODEL_DEPLOYMENT` の両方がある場合だけ Foundry を使い、未設定時は規則ベースの条件抽出を使います。

`infra/main.bicep` は環境ごとに Container Apps、Container Registry、Foundry アカウント、Cosmos DB、Application Insights、Log Analytics を作成します。`infra/dev.bicepparam`、`infra/staging.bicepparam`、`infra/prod.bicepparam`は、各環境のスケール、保持期間、ACR SKUなどの非シークレット設定を管理します。

```powershell
az bicep build --file infra/main.bicep
az deployment group what-if --resource-group <resource-group> --template-file infra/main.bicep --parameters @infra/dev.bicepparam
```

## Deployment

`dev`、`staging`、`prod`はそれぞれ別のリソースグループとAzureリソース群を使用します。現在の開発環境は`rg-dev`、リージョンは`japaneast`です。`dev`はBasic ACR・スケールゼロを許可し、`staging`/`prod`はStandard ACRを使用します。`.azure/`はローカル状態のためGitへ追加しません。

DockerfileはDocker Hubの `python:3.11-slim`、`node:24-alpine`、`nginxinc/nginx-unprivileged:1.27-alpine` をベースイメージとして使用します。各環境のBicepデプロイがその環境専用のACR（例: `abashiridevacr`）を作成し、GitHub Actionsはビルド済みのAPI/WebイメージだけをそのACRへ公開します。GitHub OIDC IDには対象環境のACRに対する`AcrPush`が必要です。

### 1. Create an environment

各環境の初回作成は、対応する`.bicepparam`を使って行います。次の例は`staging`です。`dev`では`environmentName=dev`、リソースグループ`rg-dev`、`prod`では`environmentName=prod`へ読み替えます。

```powershell
$environment = 'staging'
$resourceGroup = "rg-abashiri-$environment"
$location = 'japaneast'

az group create --name $resourceGroup --location $location
az deployment group what-if --name "abashiri-$environment-bootstrap" --resource-group $resourceGroup --template-file infra/main.bicep --parameters "@infra/$environment.bicepparam"
az deployment group create --name "abashiri-$environment-bootstrap" --resource-group $resourceGroup --template-file infra/main.bicep --parameters "@infra/$environment.bicepparam"
```

初回作成ではコンテナを作成するために暫定のquickstartイメージを使用します。アプリを利用する前に、必ず次節の不変イメージを指定したデプロイを実行してください。Foundry モデルが対象リージョンで利用できない場合は、初回作成前にリージョンまたはモデル設定を見直します。

ローカルでazd環境を管理する場合は、Bicepパラメーターも明示的に設定します。

```powershell
azd env new staging
azd env set AZURE_LOCATION japaneast
azd env set AZURE_RESOURCE_GROUP rg-abashiri-staging
azd env set AZURE_SUBSCRIPTION_ID <subscription-id>
azd env config set infra.parameters.environmentName staging
```

### 2. Deploy the application

`main`へのpush、または`Deploy dev`の手動実行で`rg-dev`へデプロイします。GitHub-hosted Linux runnerが`linux/amd64`イメージをビルドし、環境別ACRへGit SHAタグで公開した後、Bicepの`apiImage`と`webImage`へ同じ不変タグを渡します。Docker Desktopは不要です。

GitHub OIDCは`azd pipeline config --provider github --environment dev`で構成できます。対象IDには`rg-dev`のデプロイ権限と`abashiridevacr`の`AcrPush`を割り当てます。初回ブートストラップでアプリのマネージドIDに必要なロールを作成するため、初回実行者にはロール割り当ての作成権限も必要です。通常の`Deploy dev`は既存のロール割り当てを変更しません。staging/prodは初回作成のみで、イメージ昇格の自動化は含めていません。

手動で環境イメージを更新する場合は、対象環境のACRへAPI/Webイメージを公開した後、次のようにwhat-ifを通して適用します。

```powershell
az deployment group what-if --name abashiri-staging-release --resource-group rg-abashiri-staging --template-file infra/main.bicep --parameters @infra/staging.bicepparam apiImage=<staging-acr>/abashiri-concierge-system/api:<git-sha> webImage=<staging-acr>/abashiri-concierge-system/web:<git-sha>
az deployment group create --name abashiri-staging-release --resource-group rg-abashiri-staging --template-file infra/main.bicep --parameters @infra/staging.bicepparam apiImage=<staging-acr>/abashiri-concierge-system/api:<git-sha> webImage=<staging-acr>/abashiri-concierge-system/web:<git-sha>
```

## Demo and operations

カタログは既定でリポジトリ内のシードデータを使用します。`ABASHIRI_LIVE_CATALOG_ENABLED=true` を指定すると、ライブカタログを優先し、取得に失敗した場合はシードデータへ縮退します。デモ手順は [doc/demo-runbook.md](doc/demo-runbook.md)、カタログの出典・TTL・ログの取り扱いは [doc/data-governance.md](doc/data-governance.md) を参照してください。

カタログは次で検証できます。

```powershell
python .\apps\api\scripts\validate_catalog.py
```

## Public transport timetables

公共交通の時刻表検索には、北海道オープンデータプラットフォームでCC BY 4.0として配布される網走バスの公式GTFS-JPを使用します。無料の経路検索APIではなく、静的GTFSを定期取得してアプリケーション内で探索します。利用前に、配布元が案内する[利用目的確認フォーム](https://forms.gle/BhaWhWDUqnwm8WHq9)を送信してください。

確認後、次のコマンドでGTFSを取得します。ZIPはリポジトリにコミットせず、[manifest.json](apps/api/data/gtfs/manifest.json)に出典URL、ライセンス、配布先、取得UTC時刻、SHA-256、有効期間を記録します。運用ではこのコマンドをWindows タスク スケジューラやCIから定期実行してください。

```powershell
python .\apps\api\scripts\sync_gtfs.py
```

既定では`apps/api/data/gtfs/abashiri_bus.zip`を読みます。別の承認済みフィードは`ABASHIRI_GTFS_PATH`で指定できます。GTFSの`feed_info.txt`または運行日カレンダーの有効範囲外、運休日、終便後、または経路未登録の区間は公共交通として提案しません。車・徒歩などを指定していればそれらだけで再計画し、公共交通のみなら不成立として返します。