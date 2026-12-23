# ガチャ新作カレンダー＆コンプ予約ナビ

ガチャ（カプセルトイ）新作を発売月・メーカー・ジャンルで絞り込み、楽天・Amazon・Yahoo!ショッピングの「全種コンプセット」へ送客するWebアプリです。
楽天市場の公開APIを使い、**GitHub Actions が毎日自動でデータを更新**します。サーバー不要の静的サイトです。

```
gacha-navi/
├── index.html                    … アプリ本体（HTML/CSS/JS 1ファイル。冒頭の CONFIG にIDを書く）
├── data/
│   ├── seed.json                 … メーカー発表ベースの注目アイテム（ここに足すと自動で反映）
│   └── gacha.json                … 公開用データ（Actions が毎週上書き）
├── items/                        … 商品ごとの個別ページ（毎日自動生成・SEO用）
├── sitemap.xml / robots.txt      … 検索エンジン向け（自動生成）
├── og.png                        … SNSシェア時のサムネイル画像
├── scripts/build_pages.py        … 商品ページ・サイトマップを生成
├── month/ maker/ theme/          … 発売月・メーカー・作品別のまとめページ（自動生成）
├── guide/ about.html 404.html    … 読み物・コンプ確率計算ツール・運営情報（scripts/hubs.py で生成）
├── scripts/catalog.py            … メーカー名の統一、箱売り価格の除外などの共通ルール
├── scripts/fetch_gacha.py        … 楽天APIからコンプセット情報を取得（標準ライブラリのみ）
└── .github/workflows/update.yml  … 毎日 cron（06:17 JST）＋手動実行
```

---

## 公開までの手順（30分程度）

### 1. GitHub にリポジトリを作る
1. GitHub で新規リポジトリ（例：`gacha-navi`、Public でも Private でも可）を作成
2. このフォルダの中身をそのままアップロード（`.github` フォルダも忘れずに）
   - ブラウザなら「Add file → Upload files」に全ファイルをドラッグ
3. **Settings → Actions → General → Workflow permissions** を「**Read and write permissions**」に変更して Save
   （Actions が `data/gacha.json` をコミットするため）

### 2. アフィリエイトIDを `index.html` の `CONFIG` に書く
`index.html` の `<script>` 冒頭にある `CONFIG` だけを書き換えます。空欄のままでもリンクは動きます（タグなし）。

| 項目 | 入手先 | 例 |
|---|---|---|
| `rakutenAffiliateId` | 楽天アフィリエイト → 「アフィリエイトID確認」 | `1a2b3c4d.5e6f7a8b.1a2b3c4d.5e6f7a8b` |
| `amazonTag` | Amazonアソシエイト → トラッキングID | `yourname-22` |
| `valuecommerce.sid / pid` | バリューコマース → Yahoo!ショッピングと提携後、MyLinkBox の sid/pid | `3xxxxxx` / `88xxxxxxx` |
| `adsense.client` / `slots` | AdSense → 広告 → 広告ユニットごと（ディスプレイ広告・レスポンシブ）で3つ作成 | `ca-pub-123…` / `1234567890` |
| `ga4Id`（任意） | Google アナリティクス4 | `G-XXXXXXX` |

広告枠は「ヘッダー下」「リスト5件おき（`adEvery` で変更可）」「フッター上」の3か所。AdSense 未設定の間は点線の枠が表示されます。

> **ステマ規制対応**：ヘッダーに「PR」表記、フッターにアフィリエイト参加の明記、全購入リンクに `rel="sponsored"` を付けています。消さないでください。

### 3. 楽天ウェブサービスのアプリを登録する（自動更新用）
楽天ウェブサービスは **2026年に接続先が `openapi.rakuten.co.jp` に移行し、accessKey 認証が追加**されました。旧アプリIDは使えません。

1. 楽天ウェブサービス（Rakuten Developers）にログインし「アプリ ID 発行」
2. アプリの種類は「**Webアプリケーション型**」を選び、許可サイトに公開予定のURL（例：`https://gacha-navi.pages.dev`）を登録
   - 「バックエンド型」は接続元IPの許可制ですが、GitHub Actions のIPは毎回変わるため不向きです
3. 発行された **アプリID（UUID形式）** と **アクセスキー（`pk_` で始まる値）** を控える

### 4. GitHub Secrets に登録する
リポジトリの **Settings → Secrets and variables → Actions → New repository secret**

| Name | 値 | 必須 |
|---|---|---|
| `RAKUTEN_APP_ID` | アプリID（UUID） | ✅ |
| `RAKUTEN_ACCESS_KEY` | `pk_…` のアクセスキー | ✅ |
| `RAKUTEN_REFERER` | 手順3で許可したサイトURL（例：`https://gacha-navi.pages.dev/`） | ✅（Webアプリ型の場合） |
| `RAKUTEN_AFFILIATE_ID` | 楽天アフィリエイトID | 推奨（APIの商品URLがアフィリエイトURLになる） |
| `DEPLOY_HOOK_URL` | Cloudflare/Vercel の Deploy Hook URL | 任意（通常は不要） |

### 5. Cloudflare Pages（または Vercel）で公開する
**Cloudflare Pages（おすすめ：無料・商用OK・帯域無制限）**
1. Cloudflare ダッシュボード → Workers & Pages → 作成 → Pages → 「Git に接続」
2. 作成したリポジトリを選択
3. フレームワーク：**なし**／ビルドコマンド：**空欄**／出力ディレクトリ：**`/`**
4. デプロイ → `https://<プロジェクト名>.pages.dev` で公開

**Vercel の場合**：New Project → リポジトリを Import → Framework Preset「Other」→ Build Command 空欄 → Deploy
（Vercel の無料 Hobby プランは非商用が条件のため、収益化サイトは Pro プランか Cloudflare Pages を推奨）

どちらも **GitHub への push を検知して自動で再デプロイ**するので、Actions がデータをコミットするたびにサイトが更新されます。

### 6. 動作確認
1. GitHub の **Actions タブ → 「Update gacha data (weekly)」→ Run workflow** で手動実行
2. 緑のチェックになり、`data/gacha.json` に「自動更新」のコミットが入れば成功
3. 公開URLを開き、カードの「楽天市場」ボタンのURLに自分のアフィリエイトIDが入っているか確認
4. 以後は毎朝自動更新されます（失敗時は GitHub からメールが届きます）

---

## 自動更新の仕組み
1. `data/seed.json` の各アイテムについて楽天で「全種／コンプ」出品を検索 → 最安値・出品数・商品画像を付与
2. 「ガチャ 全種 コンプ 予約」などで新着コンプセットを検索 → 商品名から**発売月・全◯種・メーカー・ジャンルを自動判定**して追加（最大40件、発売月から120日で自動削除）
3. 中身に変化があったときだけ `data/gacha.json` を書き換えてコミット

**人の手を入れたいとき**：`data/seed.json` にアイテムを足すだけ（形式は既存と同じ）。メーカー公式情報の精度が欲しい注目商品はここに入れ、それ以外は自動発見に任せる運用がおすすめです。

## よくあるエラー（Actions のログ）
| ログ | 原因と対処 |
|---|---|
| `HTTP 400 … applicationId` / `accessKey` | Secrets の名前・値の入れ忘れ |
| `HTTP 403 Invalid Access Key` | キーのコピー漏れ、または `RAKUTEN_REFERER` が許可サイトと不一致 |
| `HTTP 404` が全件 | APIの版番号が変わった可能性。公式ドキュメントで最新URLを確認し、Secret `RAKUTEN_API_ENDPOINT` に設定（workflow の env にも1行追加） |
| `Permission denied … push` | 手順1-3の Workflow permissions が Read only のまま |

## 収益を伸ばす次の一手
- `?month=2026-12` や `?maker=バンダイ` のURLで絞り込み状態を共有できます。X（Twitter）での「今月の新作」投稿にそのまま使えます
- GA4 を設定すると `affiliate_click`（shop / item_id 付き）イベントでどのショップ・商品が押されているか分かります
- Amazon の商品画像・価格を表示したい場合は PA-API（売上実績が必要）を後から追加できます
