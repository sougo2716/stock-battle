# Sogo vs Rico — 10万円株式運用バトル

元手10万円の友人対決（Sogo vs Rico）のための、**完全無料・モバイルファースト・閲覧特化PWA**対戦ダッシュボードです。

---

## 運用スタイル（LINEスクショ送信 ＋ AI追記）

- **Rico** は取引後に、氏名や口座番号を隠した約定画面のスクショと一言メモをLINEでSogoに送ります。
- **Sogo** が [`AI_TRADE_GUIDE.md`](./AI_TRADE_GUIDE.md) に沿って `data/trades.json` に追記・テスト・pushすると、自動で再集計してページを公開します。

---

## 主な特徴

- **勝敗と追い上げが主役のVSスコアボード**: 現在のリード額・前回比の動き・**今日の主役**銘柄・シーズン残り日数を最上部に大きく表示。シロクマ（Sogo）× ウサギ（Rico）が勝敗で表情を変えます。
- **バトル推移グラフ**: 通常時は選択中期間の「期間増減」、指でなぞると日別の資産額・差額・売買イベントを確認できます（`1週間` / `1ヶ月` / `全期間`）。
- **日本株（単元未満株）・米国株（円貨決済）・ETF・買付余力に対応**: 株式分割時のYahoo Finance過去価格自動復元、同日内取引の `seq` 順確定、当日買い増しの日次損益、手数料・受渡確定額（`amountJpy`）完全一致、税引後配当、決着日（`endDate`）自動凍結、日別価格キャッシュ保全まで単一Pythonエンジン（[`scripts/update_prices.py`](./scripts/update_prices.py)）で厳密に計算します。
- **WBS視聴時間帯にも合わせた定期更新**: GitHub Actions（平日 JST `6:30` / `9:30` / `15:40` / `21:55` / `23:30` ＋ 土曜 `21:00` AI週報）で最新取得時点の対戦状況を自動更新します。

---

## 1. ローカルでの動作確認

ビルド不要の静的 ES Modules + CSS 構成のため、Pythonだけで動作確認できます。

```powershell
# 1) 会計エンジンの単体テストと台帳整合性チェックを実行
pip install -r scripts/requirements.txt
python -m unittest discover -s tests -v
python scripts/update_prices.py --check-ledger

# 2) 日付切り替え・データ読み込みのテスト（Node.js 22以上）
node --test tests/*.mjs

# 3) ローカルHTTPサーバーを起動
python -m http.server 8765
```

ブラウザで `http://localhost:8765` を開いてご確認ください（`?debug=1` またはフッター5回タップで右上の `?` 内に管理情報を表示できます）。

---

## 2. 2027年シーズンの開始と運用

本番台帳は2027年1月1日〜3月31日、各自10万円で設定済みです。初期化は不要です。表示は日本時間の午前0時に切り替わり、株価・為替の基準日は実際に取得した日付のままです。

開幕後は実際に約定した取引から登録してください。`scripts/init_battle.py` は台帳の初期化用です。`--demo` による検証もダッシュボードを書き換えるため、別の作業コピーで行ってください。

---

## 3. 無料公開＆プライバシー保護のおすすめ構成

`data/trades.json` には取引履歴や売買メモが記録されます。検索エンジン回避（`robots.txt` / `<meta name="robots" content="noindex, nofollow">`）と公開ファイル限定（`_site/` へ `index.html`, `manifest.webmanifest`, `robots.txt`, `sw.js`, `assets/`, `data/dashboard.json` のみを配置）をワークフロー側で自動適用しています。

### 方法A：完全非公開運用（推奨：Privateリポジトリ ＋ Cloudflare Pages ＋ Cloudflare Access）
1. このリポジトリを **Private** で作成し、Actions の定期更新無料枠内で集計します。
2. GitHub リポジトリ変数（**Settings → Secrets and variables → Actions → Variables**）に `DISABLE_PAGES` = `true` を登録すると、Actions内の GitHub Pages デプロイを自動でスキップします。
3. **Cloudflare Pages**（無料枠・Privateリポジトリ連携可）で対象ブランチを連携する際、公開ファイルを `_site/` に限定するため以下を必ず設定してください：
   - **Build command**: `mkdir -p _site/data && cp index.html manifest.webmanifest robots.txt sw.js _site/ && cp -r assets _site/assets && cp data/dashboard.json _site/data/dashboard.json`
   - **Build output directory**: `_site`
4. **必須のアクセス制御**: Cloudflare Zero Trust の **Cloudflare Access**（無料枠）でPages URLに対し **メールOTP認証（SogoとRicoのメールアドレスのみ許可）** を設定してください。これを行わないと `_site/data/dashboard.json` が一般公開される点にご注意ください（セッション切れ時はホーム画面から再認証すると最新データとService Workerが更新されます）。

### 方法B：GitHub Pages 手軽運用（Publicリポジトリ・公開注意）
1. GitHub リポジトリの **Settings → Pages → Build and deployment → Source** を **`GitHub Actions`** に設定します。
2. ワークフローが自動で `_site/` に表示用アセットと `data/dashboard.json` だけをコピーしてデプロイします（`data/trades.json` や `scripts/`, `tests/` はPages公開物に含まれません）。
3. **ご注意**: Publicリポジトリ構成では GitHub 上の `data/trades.json` および公開先の `data/dashboard.json` 経由で保有銘柄や売買メモが第三者から閲覧可能になります。2人だけのプライバシーを確実に守る場合は**方法A（Privateリポジトリ＋Cloudflare Pages＋Access認証）**をご利用ください。

※ 週次AI実況レポートの自動生成を使う場合は、Repository Secret に `GEMINI_API_KEY`（任意で Variable `GEMINI_MODEL`）を設定してください。未設定またはAPI停止時はPythonの正確な集計値のみで定型レポートを自動生成します。

---

## 4. トラブル時の復旧手順

- **誤登録した取引を訂正・取り消したい**: `data/trades.json` の該当レコードを削除せず **`"status": "CANCELLED"`** に変更してください（詳しくは [`AI_TRADE_GUIDE.md`](./AI_TRADE_GUIDE.md)）。再集計時に残高・損益がクリーンに再計算されます。
- **ティッカー入力ミスでYahoo Financeから価格が取れない**: 該当銘柄は買付約定単価で暫定評価し、ダッシュボード全体は止まりません。`trades.json` のティッカーを修正して push すれば次の実行で正規価格に切り替わります。
- **`dashboard.json` が壊れた・再生成したい**: `data/trades.json` が唯一の原本です。Actions → **Update Market Prices & Deploy Pages → Run workflow** を実行すればいつでも再構築できます。
- **価格取得が一時失敗した**: 既存 `data/dashboard.json` は保護され、`data/price_cache.json` の日別過去終値から過去の資産曲線が書き換わらないよう保全されます。
