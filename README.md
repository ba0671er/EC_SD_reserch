# SuperDelivery Price Aggregator

SuperDelivery（スーパーデリバリー）にログインし、**卸価格の開示の承認が取れたストア全件**の商品情報を Google スプレッドシートに書き出す手動実行ツールです。

取得項目:
- 商品名 (`product_name`)
- 価格 (`price`)
- 型番 (`model_number`)
- 画像URL (`image_url`)
- 送料 (`shipping_fee`)

加えて、突合・更新のために `supplier_id` / `supplier_name` / `product_id` / `product_url` / `fetched_at` も書き出します（列構成は `config.yaml` で変更可）。

> ⚠️ **利用規約と認可**: 自社で取得した SuperDelivery の会員アカウントで、**承認済み仕入先の自社用情報集約のみ**に使ってください。負荷をかけないよう `SD_REQUEST_DELAY` は 1〜2 秒以上を推奨します。

## 必要環境

- Python 3.10+
- Playwright（初回のみ Chromium のダウンロードが必要）
- Google Cloud のサービスアカウント（Sheets API / Drive API 有効化）

## セットアップ

```bash
# 1. 依存ライブラリをインストール
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
playwright install chromium

# 2. 環境変数ファイルを作成
cp .env.example .env
# .env を編集して SD_LOGIN_ID / SD_PASSWORD / GSPREAD_SPREADSHEET_ID を設定

# 3. Google サービスアカウントの鍵を配置
mkdir -p credentials
# Google Cloud Console でサービスアカウントを作り、JSON キーを
# credentials/service_account.json として保存
# 出力先のスプレッドシートをそのサービスアカウントのメールアドレスに「編集者」権限で共有
```

## 実行

```bash
# 全件取得して Google Sheets に書き込む
python -m src.main

# 動作確認用：先頭の 1 ストアのみ取得
python -m src.main --limit-suppliers 1 -v

# ログイン挙動を画面で確認したい場合
SD_HEADLESS=false python -m src.main --limit-suppliers 1 -v
```

完了すると、`GSPREAD_WORKSHEET_NAME`（既定 `products`）のシートが**いったんクリアされて**最新内容で上書きされます。差分追記が必要なら `src/sheets/writer.py` の `replace_all` を `append_rows` に切り替えてください。

## セレクタの調整（重要）

このリポジトリは「動く骨組み」までを提供します。SuperDelivery の HTML は会員ページ仕様で変更が頻繁なため、**初回のみ以下の 4 ファイルのセレクタを実 DOM に合わせて修正してください**。各ファイルの該当箇所には `# TODO:` コメントを付けています。

| ファイル | 何を直すか |
|---|---|
| `src/superdelivery/client.py` | ログインフォームの `input` の `name` 属性、送信ボタン |
| `src/superdelivery/stores.py` | 承認済みストア一覧ページのストアリンクセレクタ、ページネーション「次へ」 |
| `src/superdelivery/products.py` | 商品一覧の商品カードリンク、詳細ページの商品名／価格／型番／画像／送料セレクタ |
| `config.yaml` | `login_path` / `approved_stores_path` / `supplier_products_path` の URL |

DevTools で右クリック → Copy → Copy selector で取得した CSS セレクタを貼り付けるのが最も確実です。

## ファイル構成

```
.
├── config.yaml              # URL パスや出力列の設定
├── requirements.txt
├── .env.example
├── src/
│   ├── main.py              # エントリポイント
│   ├── sheets/writer.py     # Google Sheets への書き出し
│   └── superdelivery/
│       ├── client.py        # Playwright によるログイン
│       ├── stores.py        # 承認済みストア一覧取得
│       └── products.py      # 各ストアの商品スクレイピング
```

## トラブルシューティング

- **`SuperDelivery login appears to have failed`**: `client.py` のフォームセレクタを実際のフォームに合わせて修正してください。`SD_HEADLESS=false` でブラウザを表示すると原因が判別しやすいです。
- **ストアが 0 件**: `stores.py` のリンクセレクタが想定と違います。実ページの「マイメーカー」DOM を見て `select(...)` を書き換えてください。
- **`gspread.exceptions.APIError 403`**: スプレッドシートをサービスアカウントのメールに共有していません。共有設定を確認。
- **巨大なストアで時間がかかる**: `config.yaml` の `max_pages_per_supplier` を一時的に下げるか、`--limit-suppliers` で段階的に検証してください。
