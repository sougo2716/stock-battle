# AI Trade Entry SOP (Sogo専用：10秒取引登録ガイド)

Rico（またはSogo本人）が取引したら、**証券アプリの約定スクショ＋一言メモ**をLINEで受け取り、以下の手順でAIに `data/trades.json` を更新させて push します。

---

## 1. フロー全体（所要約10秒）

1. **LINEで受け取る**
   - Ricoから「約定画面スクショ」＋「（任意）買った理由のひとこと」が届く。
2. **このリポジトリを開いた状態でAIに貼る**
   - 下のテンプレートにスクショを添えてAIへ渡す。
3. **検証して push**
   - AIが `data/trades.json` を追記＆単体テスト＋再集計を実行。
   - `git add data/trades.json`（ライブ価格取得できる環境なら `dashboard.json` も）→ `commit` → `push` すると、GitHub Actionsが自動集計＆公開します。
4. **LINEで一言返信**
   - 「反映したよ！（今夜・翌朝には最新株価になるよ）」と返信。

---

## 2. AIへのコピペ用プロンプト

```text
Rico（またはSogo）の新しい約定スクショを `data/trades.json` に追記して、整合性テストまで通して。

【プレイヤー】: rico  （または sogo）
【買った/売った理由メモ】: ○○○  （なければ空文字 ""）
【補足（スクショに見切れている項目があれば）】: 為替 152.3円 / 手数料 0円 等

ルール:
1. 台帳が空なら最初は `seq = 1`。以後は取消済みも含めた既存の最大 `seq` に1を足して、取引ごとに重複しない連番を使う。同じ約定を二重登録しないこと。
2. `id` は一意（例: `trd_012`）にし、`executedAt` は約定時刻 `"HH:MM"`（2桁ゼロ埋め、不明時は `""` 可。順番は `seq` が最優先されます）。
3. 証券画面の項目に注意:
   - 約定日 `date`: 日本株は東証営業日、**米国株は現地約定日（または直近営業日）**を使う（例: JST土曜朝の約定は現地金曜の日付）。土日の日付を入れても終値基準日内なら末尾営業日へ自動算入されます。
   - 日本株・東証ETFティッカーは `.T` を付ける（英字混在例: `130A.T`）。JPY取引で `fxRate` を書く場合は必ず `1` にする。
   - 米国株の「円貨決済」では確定した受渡円額を `amountJpy` に入れれば、`fxRate` 未記載でも実質為替が自動算出されます（`NaN` にはなりません）。通貨単位の取り違え（例: `$100` を `amountJpy: 100`）は `--check-ledger` / バリデーションで自動検出されます。米国株の売却時は円貨決済ベースで円現金に戻ります。
   - 配当 (`DIVIDEND`) は必ず**税引後の手取り円額**を `amountJpy` に設定し、`shares: 1, price: <amountJpy>` ではなく `amountJpy` を正とする。
   - `status` は `"ACTIVE"`（誤登録を取り消す場合も物理削除せず `"CANCELLED"` にする）。
   - `date` はバトル期間内（`startDate`〜`endDate`）とすること。
4. 編集後、必ず以下の2つを実行して PASS を確認すること:
   - `python -m unittest discover -s tests -v`
   - `python scripts/update_prices.py --check-ledger`
```

---

## 3. `data/trades.json` フィールドリファレンス

| フィールド | 必須 | 説明・例 |
|---|---|---|
| `id` | ○ | 一意ID（例: `"trd_012"`） |
| `seq` | ○ | 重複禁止の連番整数。同日約定の処理順を確定（例: `12`） |
| `playerId` | ○ | `"sogo"` または `"rico"` |
| `date` | ○ | 約定日 `"YYYY-MM-DD"`（日本株は東証営業日・米国株は現地約定日、バトル期間内） |
| `executedAt` | 推奨 | `"HH:MM"`（2桁ゼロ埋め、例: `"10:15"`。不明時は `""` 可） |
| `side` | ○ | `"BUY"` / `"SELL"` / `"DIVIDEND"` / `"SPLIT"` |
| `assetType` | ○ | `"JP_STOCK"` / `"US_STOCK"` / `"ETF"` |
| `ticker` | ○ | `"7203.T"`, `"130A.T"`, `"NVDA"`, `"1489.T"` 等 |
| `name` | ○ | 表示銘柄名（日本語でわかりやすく、例: `"トヨタ自動車"`） |
| `shares` | `BUY`/`SELL` | 株数（単元未満・小数株可、例: `5`, `0.25`） |
| `price` | `BUY`/`SELL` | 約定単価（現地通貨建て） |
| `currency` | ○ | `"JPY"` または `"USD"` |
| `fxRate` | `USD`時 | 適用為替レート USD/JPY（JPY時は `1`） |
| `feeJpy` | 任意 | 取引手数料（円・なければ `0`。売買時の現金増減およびログ表示金額に含まれます） |
| `amountJpy` | `DIVIDEND` | 税引後の配当受取額（円）。`BUY`/`SELL` でも指定すると確定受渡円額として残高・ログに優先適用 |
| `splitRatio` | `SPLIT` | 分割比率（2分割なら `2`、併合1/5なら `0.2`） |
| `thesis` | 任意 | 1行の購入・売却理由（空 `""` 可） |
| `status` | ○ | `"ACTIVE"`（取消時は `"CANCELLED"` に変更し履歴を残す） |

---

## 4. 誤登録・訂正のやり方（絶対に物理削除しない）

- 前回登録した取引が間違いだった場合、そのオブジェクトを配列から消さずに **`"status": "CANCELLED"`** に変更してください（`CANCELLED` 行は `seq` 重複や金額検証でCIを止めません。**修正版を再登録する場合は新しい `id` と新しい `seq = max + 1` を振ってください**）。
- 変更後は必ず単体テストと厳格台帳チェックを実行：
  ```bash
  python -m unittest discover -s tests -v
  python scripts/update_prices.py --check-ledger
  ```
- 本番環境の市場価格で即座に反映したい場合は `yfinance` 環境で `python scripts/update_prices.py` を実行して `data/dashboard.json` もコミットするか、push して GitHub Actions にお任せください。
