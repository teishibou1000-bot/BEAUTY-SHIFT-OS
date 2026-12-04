# クラウドに公開する(iPhoneから使えるようにする)

BEAUTY SHIFT OS をクラウドのサーバーに置くと、iPhoneのSafariから
素材アップロード → AI分類 → 台本 → 録音 → 自動編集 → 確認・保存 まで完結します。
Macは不要です。

## 全体の構成

```
iPhone(Safari)
   │  画面の操作・録音
   ▼
Render(管理画面 + 動画編集サーバー / FFmpeg)── Claude API(分類・台本)
   │
   ▼
Cloudflare R2(素材・録音・完成動画の保存)
```

- 動画の編集はRenderのサーバーで行うので、iPhoneに負荷はかかりません
- 動画の素材はiPhoneからR2へ直接送られます
- 編集中にiPhoneを閉じても、処理は続きます

## 事前に用意するもの

1. GitHub の BEAUTY-SHIFT-OS リポジトリ(済)
2. Cloudflare R2 のバケットとキー → [R2_SETUP.md](R2_SETUP.md)
3. Claude API のキー → https://console.anthropic.com
4. Render のアカウント → https://render.com (GitHubアカウントで登録できます)

## 手順

### 1. Renderでサービスを作る

1. Render にログイン →「New」→「Blueprint」
2. GitHubの `BEAUTY-SHIFT-OS` を選ぶ(`render.yaml` が読み込まれます)
3. 公開するブランチを選ぶ(mainにマージ後は main。試すだけなら作業ブランチでも可)
4. 入力を求められる値を、Renderの画面に直接入力する
   - `APP_PASSWORD`: 管理画面のパスワード(長めのものを自分で決める)
   - `R2_ACCOUNT_ID` / `R2_ACCESS_KEY_ID` / `R2_SECRET_ACCESS_KEY`: R2で控えた値
   - `ANTHROPIC_API_KEY`: Claude APIのキー
5.「Apply」でデプロイ開始。数分で `https://beauty-shift-os-xxxx.onrender.com` のようなURLができます

> インスタンスは **Standard 以上**を選んでください。動画編集にメモリ2GB程度が必要です。
> 無料(Free)プランは15分使わないと停止し、編集途中で止まることがあります。

### 2. R2にRenderのURLを登録する(CORS)

[R2_SETUP.md](R2_SETUP.md) の手順4の `AllowedOrigins` に、手順1でできたURL
(例 `https://beauty-shift-os-xxxx.onrender.com`)を追加して保存します。
これをしないとiPhoneからのアップロードが「通信エラー」になります。

### 3. iPhoneで開く

1. iPhoneのSafariでURLを開き、ユーザー名(何でも可)と `APP_PASSWORD` でログイン
2. 共有ボタン →「ホーム画面に追加」でアプリのように使えます
3. 初回の録音時に「マイクの使用を許可」してください

## 使い方(1本の流れ)

| 画面 | やること |
|---|---|
| 1 素材 | 動画・写真を選んで、公開同意を記録してアップロード → 「AIで分類」→ 違っていたら直す |
| 2 台本 | 施術メモ・薬剤情報を書く →「AIで台本を作る」→ 原稿・タイトル・概要欄を手直し |
| 3 録音 | セクションごとに「● 録音」→ 聞き直して「この録音を使う」 |
| 4 編集・確認 | 「長尺+ショート3本を作る」→ 完成したら再生して確認 → 保存 → 文章をコピーしてYouTubeへ |

## 費用の目安

- Render: Standard インスタンスの月額(最新の料金はRenderの料金ページで確認)
- Cloudflare R2: 無料枠を超えた保存量の分のみ
- Claude API: 使った分だけ(分類は素材1件ごと、台本は1本ごとに呼び出し)

## 困ったとき

- **ログイン画面が出ない/パスワードが通らない**: Renderの Environment で `APP_PASSWORD` を確認
- **アップロードが通信エラー**: R2のCORSにRenderのURLが入っているか確認
- **録音ボタンが出ない**: `https://` のURLをSafariで開いているか確認。設定 > Safari > マイク を「確認」か「許可」に
- **編集が「中断されました」**: サーバーの再起動(デプロイ)と重なった可能性。もう一度「編集する」を押す
