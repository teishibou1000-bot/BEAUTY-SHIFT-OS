# Cloudflare R2 の設定手順(初心者向け)

所要時間: 15〜20分。iPhoneのSafariだけで設定できます。

手順4(CORS)は、Renderに公開してアプリのURLが決まってから行います。

> アクセスキーとシークレットキーは、チャットやメール、Notionに貼らないでください。
> `.env` ファイルにだけ書きます。

## 1. Cloudflareのアカウントを作る

1. https://dash.cloudflare.com/sign-up を開く
2. メールアドレスとパスワードを入力して登録
3. 届いた確認メールのリンクを押す

## 2. R2を使えるようにする

1. ダッシュボード左のメニューで「ストレージとデータベース(Storage & databases)」→「R2」を開く
2. R2の利用開始を案内されたら、支払い方法(クレジットカード等)を登録する
   - R2は無料枠があり、毎月一定の保存量・操作回数までは料金がかかりません。超えた分だけ請求されます
   - 支払い方法の登録をしないと、API トークン(キー)を作れません

## 3. バケット(保存場所)を作る

1. R2の画面で「バケットを作成(Create bucket)」
2. 名前: `beauty-shift-media`
3. 場所(Location)は「自動(Automatic)」のままでOK
4. 「作成」を押す
5. **公開設定(Public access)はオンにしない**。お客様の素材を守るため非公開のまま使います

## 4. ブラウザからのアップロードを許可する(CORS)

iPhoneのブラウザから直接R2へ送るために必要です。

1. 作ったバケット `beauty-shift-media` を開く →「設定(Settings)」
2. 「CORSポリシー(CORS Policy)」の「追加 / 編集」
3. 次の内容を貼り付けて保存
   (`https://あなたの管理画面のアドレス` は、管理画面を公開したときのURLに置き換えます。
   まずは手元で試す場合の `http://localhost:8000` も入れています)

```json
[
  {
    "AllowedOrigins": ["http://localhost:8000", "https://あなたの管理画面のアドレス"],
    "AllowedMethods": ["GET", "PUT", "HEAD"],
    "AllowedHeaders": ["Content-Type"],
    "ExposeHeaders": ["ETag"],
    "MaxAgeSeconds": 3600
  }
]
```

## 5. APIトークン(アクセスキー)を作る

1. R2の概要(Overview)画面の「API トークン(API Tokens)」の「管理(Manage)」
2. 「アカウントAPIトークンを作成(Create Account API token)」
3. 名前: `beauty-shift-os`
4. 権限: **オブジェクトの読み取りと書き込み(Object Read & Write)**
5. 対象: **特定のバケットのみ(Apply to specific buckets only)** → `beauty-shift-media` を選ぶ
6. 「APIトークンを作成」
7. 次の画面に出る値を控える(**シークレットは二度と表示されません**)
   - アクセスキーID(Access Key ID)
   - シークレットアクセスキー(Secret Access Key)
   - S3エンドポイント `https://<アカウントID>.r2.cloudflarestorage.com` の `<アカウントID>` 部分

## 6. 控えた値を安全に保管する(iPhoneだけで作業する場合)

`.env` ファイルは使いません。値は次の Render の設定画面に直接貼ります。それまでの間は:

- iPhoneの「パスワード」アプリ(または「メモ」をロックしたもの)に保管する
- チャット・メール・Notion・LINEには貼らない

Renderに入れる名前と値の対応:

| Renderの名前 | 入れる値 |
|---|---|
| `R2_ACCOUNT_ID` | アカウントID |
| `R2_ACCESS_KEY_ID` | アクセスキーID |
| `R2_SECRET_ACCESS_KEY` | シークレットアクセスキー |
| `R2_BUCKET` | `beauty-shift-media` |

(Macで動かす場合は、従来どおり `.env` に同じ名前で書き、`python scripts/check_r2.py` で確認できます)

## 7. つながったか確認する

Renderに公開した後、アプリの一覧画面の下にある「設定チェック」を開いて「チェックする」を押します。

- 「保存先(R2)」が ✓ → キーとバケットは正しい
- 「iPhoneからのアップロード(CORS)」が ✓ → 手順4のCORSも正しい

ここで ✕ が出たら、表示された文章を(キーの値は伏せて)教えてください。

## 困ったとき

- **403 / SignatureDoesNotMatch**: キーのコピーミスが多いです。前後の空白を消して貼り直す
- **NoSuchBucket**: `R2_BUCKET` の名前とバケット名が一致しているか確認
- **アップロードが「通信エラー」になる**: 手順4のCORSに、今開いている管理画面のアドレスが入っているか確認
- **キーを漏らしてしまった**: 手順5の画面でそのトークンを削除(Roll / Delete)し、作り直す
