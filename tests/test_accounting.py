import json
import math
import re
import sys
import tempfile
import types
import unittest
from pathlib import Path
from unittest import mock

import pandas as pd

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "scripts"))

import update_prices as engine  # noqa: E402


def make_battle_doc(start_date="2026-10-01", end_date="2026-12-31", trades=None, reverse_players=False):
    players = [
        {"id": "sogo", "name": "Sogo", "color": "#0EA5E9"},
        {"id": "rico", "name": "Rico", "color": "#EC4899"},
    ]
    if reverse_players:
        players.reverse()
    return {
        "battle": {
            "title": "SOGO vs RICO",
            "startDate": start_date,
            "endDate": end_date,
            "initialCapitalJpy": 100000,
            "players": players,
        },
        "trades": trades or [],
    }


class TestAccountingEngine(unittest.TestCase):
    def test_01_moving_average_buy_partial_sell_full_sell_and_rebuy(self):
        doc = make_battle_doc(
            trades=[
                {"id": "t1", "seq": 1, "playerId": "sogo", "date": "2026-10-01", "side": "BUY", "assetType": "JP_STOCK", "ticker": "7203.T", "name": "トヨタ", "shares": 10, "price": 2000, "currency": "JPY"},
                {"id": "t2", "seq": 2, "playerId": "sogo", "date": "2026-10-02", "side": "BUY", "assetType": "JP_STOCK", "ticker": "7203.T", "name": "トヨタ", "shares": 10, "price": 3000, "currency": "JPY"},
                {"id": "t3", "seq": 3, "playerId": "sogo", "date": "2026-10-05", "side": "SELL", "assetType": "JP_STOCK", "ticker": "7203.T", "name": "トヨタ", "shares": 20, "price": 2700, "currency": "JPY", "thesis": "一旦全売却"},
                {"id": "t4", "seq": 4, "playerId": "sogo", "date": "2026-10-06", "side": "BUY", "assetType": "JP_STOCK", "ticker": "7203.T", "name": "トヨタ", "shares": 5, "price": 2600, "currency": "JPY", "thesis": "再エントリー"},
            ]
        )
        dates = pd.bdate_range("2026-10-01", "2026-10-06")
        prices = pd.DataFrame({"7203.T": [2100.0, 2900.0, 2700.0, 2800.0]}, index=dates)
        usdjpy = pd.Series([150.0] * len(dates), index=dates)

        dash = engine.compute_dashboard(doc, [], prices, usdjpy, is_demo=True)
        sogo = dash["players"]["sogo"]
        # Cash: 100000 - 20000 - 30000 + 54000 - 13000 = 91000
        self.assertEqual(sogo["cashJpy"], 91000)
        self.assertEqual(sogo["realizedPnlJpy"], 4000)
        h = sogo["holdings"][0]
        self.assertEqual(h["shares"], 5)
        self.assertEqual(h["avgCostNative"], 2600.0)
        self.assertEqual(h["firstBuyDate"], "2026-10-06")
        self.assertEqual(h["thesis"], "再エントリー")
        self.assertEqual(h["dayChangeJpy"], (2800 - 2600) * 5)

    def test_02_exact_full_capital_spend_zero_cash(self):
        doc = make_battle_doc(
            trades=[
                {"id": "t1", "seq": 1, "playerId": "sogo", "date": "2026-10-01", "side": "BUY", "assetType": "JP_STOCK", "ticker": "7203.T", "name": "トヨタ", "shares": 40, "price": 2500, "currency": "JPY"}
            ]
        )
        dates = pd.bdate_range("2026-10-01", "2026-10-02")
        prices = pd.DataFrame({"7203.T": [2500.0, 2600.0]}, index=dates)
        usdjpy = pd.Series([150.0, 150.0], index=dates)

        dash = engine.compute_dashboard(doc, [], prices, usdjpy, is_demo=True)
        self.assertEqual(dash["players"]["sogo"]["cashJpy"], 0)
        self.assertEqual(dash["players"]["sogo"]["totalEquityJpy"], 104000)
        self.assertEqual(dash["meta"]["warnings"], [])

    def test_03_mid_battle_overdraft_emits_warning(self):
        doc = make_battle_doc(
            trades=[
                {"id": "t1", "seq": 1, "playerId": "sogo", "date": "2026-10-01", "side": "BUY", "assetType": "JP_STOCK", "ticker": "7203.T", "name": "トヨタ", "shares": 100, "price": 2000, "currency": "JPY"},
                {"id": "t2", "seq": 2, "playerId": "sogo", "date": "2026-10-02", "side": "SELL", "assetType": "JP_STOCK", "ticker": "7203.T", "name": "トヨタ", "shares": 100, "price": 2200, "currency": "JPY"},
            ]
        )
        dates = pd.bdate_range("2026-10-01", "2026-10-02")
        prices = pd.DataFrame({"7203.T": [2000.0, 2200.0]}, index=dates)
        usdjpy = pd.Series([150.0, 150.0], index=dates)

        dash = engine.compute_dashboard(doc, [], prices, usdjpy, is_demo=True)
        self.assertTrue(any("0円未満" in w for w in dash["meta"]["warnings"]))

    def test_04_same_day_buy_sell_ordering_by_seq_and_time(self):
        # Even though trd_z comes lexicographically after trd_a, seq/executedAt puts BUY before SELL
        doc = make_battle_doc(
            trades=[
                {"id": "trd_a", "seq": 2, "executedAt": "14:00", "playerId": "sogo", "date": "2026-10-01", "side": "SELL", "assetType": "JP_STOCK", "ticker": "7203.T", "name": "トヨタ", "shares": 1, "price": 1100, "currency": "JPY"},
                {"id": "trd_z", "seq": 1, "executedAt": "09:30", "playerId": "sogo", "date": "2026-10-01", "side": "BUY", "assetType": "JP_STOCK", "ticker": "7203.T", "name": "トヨタ", "shares": 1, "price": 1000, "currency": "JPY"},
            ]
        )
        dates = pd.bdate_range("2026-10-01", "2026-10-01")
        prices = pd.DataFrame({"7203.T": [900.0]}, index=dates)
        usdjpy = pd.Series([150.0], index=dates)

        dash = engine.compute_dashboard(doc, [], prices, usdjpy, is_demo=True)
        self.assertEqual(dash["players"]["sogo"]["totalEquityJpy"], 100100)
        self.assertEqual(dash["scoreboard"]["leaderId"], "sogo")

    def test_05_usd_fx_pnl_unaffected_by_fee_and_invalid_fx_rejected(self):
        doc = make_battle_doc(
            trades=[
                {"id": "u1", "seq": 1, "playerId": "rico", "date": "2026-10-01", "side": "BUY", "assetType": "US_STOCK", "ticker": "AAPL", "name": "Apple", "shares": 2, "price": 100.0, "currency": "USD", "fxRate": 140.0, "feeJpy": 500}
            ]
        )
        dates = pd.bdate_range("2026-10-01", "2026-10-02")
        prices = pd.DataFrame({"AAPL": [100.0, 110.0]}, index=dates)
        usdjpy = pd.Series([140.0, 140.0], index=dates)

        dash = engine.compute_dashboard(doc, [], prices, usdjpy, is_demo=True)
        h = dash["players"]["rico"]["holdings"][0]
        # FX didn't change (140 -> 140), so fxPnlJpy MUST be 0 even with feeJpy=500!
        self.assertEqual(h["fxPnlJpy"], 0)
        self.assertEqual(dash["players"]["rico"]["cashJpy"], 100000 - 28500)

        bad_fx_doc = make_battle_doc(
            trades=[
                {"id": "u2", "playerId": "rico", "date": "2026-10-01", "side": "BUY", "assetType": "US_STOCK", "ticker": "AAPL", "shares": 1, "price": 100.0, "currency": "USD", "fxRate": 1.0}
            ]
        )
        with self.assertRaises(ValueError):
            engine.validate_and_normalize_trades(bad_fx_doc)

    def test_06_stock_split_preserves_equity_and_halves_avg_cost(self):
        doc = make_battle_doc(
            trades=[
                {"id": "b1", "seq": 1, "playerId": "sogo", "date": "2026-10-01", "side": "BUY", "assetType": "JP_STOCK", "ticker": "7203.T", "name": "トヨタ", "shares": 10, "price": 3000, "currency": "JPY"},
                {"id": "sp1", "seq": 2, "playerId": "sogo", "date": "2026-10-02", "side": "SPLIT", "assetType": "JP_STOCK", "ticker": "7203.T", "name": "トヨタ", "splitRatio": 2.0, "currency": "JPY"},
            ]
        )
        dates = pd.bdate_range("2026-10-01", "2026-10-02")
        prices = pd.DataFrame({"7203.T": [3000.0, 1500.0]}, index=dates)
        usdjpy = pd.Series([150.0, 150.0], index=dates)

        dash = engine.compute_dashboard(doc, [], prices, usdjpy, is_demo=True)
        h = dash["players"]["sogo"]["holdings"][0]
        self.assertEqual(h["shares"], 20.0)
        self.assertEqual(h["avgCostNative"], 1500.0)
        self.assertEqual(h["marketValueJpy"], 30000)
        self.assertEqual(dash["players"]["sogo"]["totalEquityJpy"], 100000)

    def test_07_soft_cancelled_trade_excluded(self):
        doc = make_battle_doc(
            trades=[
                {"id": "b1", "seq": 1, "status": "CANCELLED", "playerId": "rico", "date": "2026-10-01", "side": "BUY", "assetType": "JP_STOCK", "ticker": "6758.T", "name": "ソニー", "shares": 10, "price": 3000, "currency": "JPY"}
            ]
        )
        dates = pd.bdate_range("2026-10-01", "2026-10-02")
        prices = pd.DataFrame({"6758.T": [3000.0, 3200.0]}, index=dates)
        usdjpy = pd.Series([150.0, 150.0], index=dates)

        dash = engine.compute_dashboard(doc, [], prices, usdjpy, is_demo=True)
        self.assertEqual(dash["players"]["rico"]["cashJpy"], 100000)
        self.assertEqual(len(dash["players"]["rico"]["holdings"]), 0)
        self.assertEqual(len(dash["recentTrades"]), 0)

    def test_08_dividend_credit_uses_amount_jpy(self):
        doc = make_battle_doc(
            trades=[
                {"id": "b1", "seq": 1, "playerId": "rico", "date": "2026-10-01", "side": "BUY", "assetType": "JP_STOCK", "ticker": "6758.T", "name": "ソニー", "shares": 6, "price": 3000, "currency": "JPY"},
                {"id": "d1", "seq": 2, "playerId": "rico", "date": "2026-10-02", "side": "DIVIDEND", "assetType": "JP_STOCK", "ticker": "6758.T", "name": "ソニー", "shares": 6, "price": 30, "amountJpy": 180, "currency": "JPY"},
            ]
        )
        dates = pd.bdate_range("2026-10-01", "2026-10-02")
        prices = pd.DataFrame({"6758.T": [3000.0, 3350.0]}, index=dates)
        usdjpy = pd.Series([150.0, 150.0], index=dates)

        dash = engine.compute_dashboard(doc, [], prices, usdjpy, is_demo=True)
        self.assertEqual(dash["players"]["rico"]["dividendsJpy"], 180)
        self.assertEqual(dash["players"]["rico"]["cashJpy"], 100000 - 18000 + 180)

    def test_09_exact_one_yen_rounding_consistency(self):
        # Fractional USD shares create .5 fractional yen totals
        doc = make_battle_doc(
            trades=[
                {"id": "b1", "seq": 1, "playerId": "sogo", "date": "2026-10-01", "side": "BUY", "assetType": "US_STOCK", "ticker": "NVDA", "name": "NVIDIA", "shares": 1.5, "price": 132.33, "currency": "USD", "fxRate": 149.55},
                {"id": "b2", "seq": 2, "playerId": "rico", "date": "2026-10-01", "side": "BUY", "assetType": "US_STOCK", "ticker": "AAPL", "name": "Apple", "shares": 0.77, "price": 228.41, "currency": "USD", "fxRate": 149.55},
            ]
        )
        dates = pd.bdate_range("2026-10-01", "2026-10-10")
        prices = pd.DataFrame({"NVDA": [133.11 + i * 0.43 for i in range(len(dates))], "AAPL": [229.17 + i * 0.31 for i in range(len(dates))]}, index=dates)
        usdjpy = pd.Series([149.55 + i * 0.27 for i in range(len(dates))], index=dates)

        dash = engine.compute_dashboard(doc, [], prices, usdjpy, is_demo=True)
        for pt in dash["history"]:
            self.assertEqual(pt["sogoEquity"] - pt["ricoEquity"], pt["spreadJpy"])
        sb = dash["scoreboard"]
        if not sb["isTie"]:
            self.assertEqual(sb["toOvertakeJpy"], sb["leadAmountJpy"] + 1)

    def test_10_price_cache_preserves_past_history_on_outage(self):
        dates = pd.bdate_range("2026-10-01", "2026-10-05")
        full_idx = pd.date_range("2026-10-01", "2026-10-05", freq="D")
        cached = {
            "price": 1100.0,
            "asOf": "2026-10-02",
            "history": {
                "2026-10-01": 1000.0,
                "2026-10-02": 1100.0,
            },
        }
        # Outage on 2026-10-05: live_series is None
        aligned, updated, as_of, flag = engine.resolve_market_series_from_cache(
            sym="7203.T",
            dates=dates,
            full_idx=full_idx,
            live_series=None,
            cached_entry=cached,
            provisional_price=1000.0,
        )
        self.assertEqual(flag, "stale")
        self.assertEqual(as_of, "2026-10-02")
        # Oct 1 MUST remain 1000.0, NOT overwritten by 1100.0!
        self.assertEqual(float(aligned.loc[pd.Timestamp("2026-10-01")]), 1000.0)
        self.assertEqual(float(aligned.loc[pd.Timestamp("2026-10-05")]), 1100.0)
        self.assertEqual(updated["history"]["2026-10-01"], 1000.0)

    def test_11_unpriced_typo_ticker_falls_back_without_crashing(self):
        dates = pd.bdate_range("2026-10-01", "2026-10-02")
        full_idx = pd.date_range("2026-10-01", "2026-10-02", freq="D")
        aligned, _, _, flag = engine.resolve_market_series_from_cache(
            sym="999999.T",
            dates=dates,
            full_idx=full_idx,
            live_series=None,
            cached_entry=None,
            provisional_price=2500.0,
        )
        self.assertEqual(flag, "unpriced")
        self.assertEqual(float(aligned.iloc[-1]), 2500.0)

    def test_12_empty_trades_and_weekend_day_zero(self):
        doc = make_battle_doc(start_date="2026-10-03", end_date="2026-12-31", trades=[])
        prices, usdjpy = engine.build_demo_market_data([], "2026-10-03", "2026-10-03")
        dash = engine.compute_dashboard(doc, [], prices, usdjpy, is_demo=False)
        self.assertTrue(dash["scoreboard"]["isTie"])
        self.assertEqual(dash["meta"]["activeTradesCount"], 0)
        self.assertIn("開幕", dash["scoreboard"]["dailyHeadline"])
        self.assertEqual(dash["players"]["sogo"]["totalEquityJpy"], 100000)

    def test_13_oversell_unowned_sell_and_zero_price_rejected(self):
        doc = make_battle_doc(
            trades=[
                {"id": "s1", "seq": 1, "playerId": "sogo", "date": "2026-10-02", "side": "SELL", "assetType": "JP_STOCK", "ticker": "7203.T", "name": "トヨタ", "shares": 3, "price": 2500, "currency": "JPY"}
            ]
        )
        dates = pd.bdate_range("2026-10-01", "2026-10-02")
        prices = pd.DataFrame({"7203.T": [2500.0, 2500.0]}, index=dates)
        usdjpy = pd.Series([150.0, 150.0], index=dates)

        dash = engine.compute_dashboard(doc, [], prices, usdjpy, is_demo=True)
        self.assertEqual(dash["players"]["sogo"]["cashJpy"], 100000)
        self.assertTrue(len(dash["meta"]["warnings"]) >= 1)

        zero_price = make_battle_doc(
            trades=[
                {"id": "b0", "playerId": "sogo", "date": "2026-10-01", "side": "BUY", "assetType": "JP_STOCK", "ticker": "7203", "shares": 1, "price": 0}
            ]
        )
        with self.assertRaises(ValueError):
            engine.validate_and_normalize_trades(zero_price)

    def test_14_ticker_normalization_and_player_order_independence(self):
        self.assertEqual(engine.normalize_ticker("7203", "JP_STOCK", "JPY"), "7203.T")
        self.assertEqual(engine.normalize_ticker("130a", "JP_STOCK", "JPY"), "130A.T")
        self.assertEqual(engine.normalize_ticker("nvda", "US_STOCK", "USD"), "NVDA")

        trades = [
            {"id": "t1", "seq": 1, "playerId": "sogo", "date": "2026-10-01", "side": "BUY", "assetType": "JP_STOCK", "ticker": "7203.T", "name": "トヨタ", "shares": 10, "price": 2000, "currency": "JPY"}
        ]
        dates = pd.bdate_range("2026-10-01", "2026-10-02")
        prices = pd.DataFrame({"7203.T": [2000.0, 2200.0]}, index=dates)
        usdjpy = pd.Series([150.0, 150.0], index=dates)

        dash_norm = engine.compute_dashboard(make_battle_doc(trades=trades, reverse_players=False), [], prices, usdjpy, is_demo=True)
        dash_rev = engine.compute_dashboard(make_battle_doc(trades=trades, reverse_players=True), [], prices, usdjpy, is_demo=True)
        self.assertEqual(dash_norm["players"]["sogo"]["totalEquityJpy"], dash_rev["players"]["sogo"]["totalEquityJpy"])
        self.assertEqual(dash_norm["scoreboard"]["leaderId"], "sogo")
        self.assertEqual(dash_rev["scoreboard"]["leaderId"], "sogo")

    def test_15_unadjust_close_for_splits(self):
        dates = pd.bdate_range("2026-10-01", "2026-10-05")
        adjusted_close = pd.Series([1000.0, 1000.0, 1000.0], index=dates)
        splits = pd.Series([0.0, 0.0, 2.0], index=dates)
        unadjusted = engine.unadjust_close_for_splits(adjusted_close, splits)
        self.assertEqual(list(unadjusted.values), [2000.0, 2000.0, 1000.0])

        doc = make_battle_doc(
            trades=[
                {"id": "b1", "seq": 1, "playerId": "sogo", "date": "2026-10-01", "side": "BUY", "assetType": "JP_STOCK", "ticker": "7974.T", "name": "任天堂", "shares": 1, "price": 2000, "currency": "JPY"},
                {"id": "sp1", "seq": 2, "playerId": "sogo", "date": "2026-10-05", "side": "SPLIT", "assetType": "JP_STOCK", "ticker": "7974.T", "name": "任天堂", "splitRatio": 2, "currency": "JPY"},
            ]
        )
        prices = pd.DataFrame({"7974.T": unadjusted.values}, index=dates)
        usdjpy = pd.Series([150.0, 150.0, 150.0], index=dates)
        dash = engine.compute_dashboard(doc, [], prices, usdjpy, is_demo=True)

        self.assertEqual([pt["sogoEquity"] for pt in dash["history"]], [100000, 100000, 100000])
        sogo_pos = dash["players"]["sogo"]["holdings"][0]
        self.assertEqual(sogo_pos["shares"], 2.0)
        self.assertEqual(sogo_pos["dayChangeJpy"], 0)

    def test_16_addon_buy_today_day_change(self):
        doc = make_battle_doc(
            trades=[
                {"id": "b1", "seq": 1, "playerId": "rico", "date": "2026-10-01", "side": "BUY", "assetType": "JP_STOCK", "ticker": "7203.T", "name": "トヨタ", "shares": 10, "price": 2000, "currency": "JPY"},
                {"id": "b2", "seq": 2, "playerId": "rico", "date": "2026-10-02", "side": "BUY", "assetType": "JP_STOCK", "ticker": "7203.T", "name": "トヨタ", "shares": 5, "price": 2150, "currency": "JPY"},
            ]
        )
        dates = pd.bdate_range("2026-10-01", "2026-10-02")
        prices = pd.DataFrame({"7203.T": [2000.0, 2200.0]}, index=dates)
        usdjpy = pd.Series([150.0, 150.0], index=dates)

        dash = engine.compute_dashboard(doc, [], prices, usdjpy, is_demo=True)
        rico_pos = dash["players"]["rico"]["holdings"][0]
        # 10 shares from prev close (+200/sh = +2,000) + 5 shares bought today @2150 (+50/sh = +250)
        self.assertEqual(rico_pos["dayChangeJpy"], 2250)
        self.assertEqual(
            dash["scoreboard"]["dailyMover"],
            {"playerId": "rico", "ticker": "7203.T", "name": "トヨタ", "dayChangeJpy": 2250},
        )

    def test_17_dividend_only_ticker_no_crash(self):
        doc = make_battle_doc(
            trades=[
                {"id": "b1", "seq": 1, "playerId": "sogo", "date": "2026-10-01", "side": "BUY", "assetType": "JP_STOCK", "ticker": "7203.T", "name": "トヨタ", "shares": 10, "price": 2000, "currency": "JPY"},
                {"id": "d1", "seq": 2, "playerId": "rico", "date": "2026-10-02", "side": "DIVIDEND", "assetType": "JP_STOCK", "ticker": "9999.T", "name": "過去配当銘柄", "amountJpy": 350, "currency": "JPY"},
            ]
        )
        dates = pd.bdate_range("2026-10-01", "2026-10-02")
        prices = pd.DataFrame({"7203.T": [2000.0, 2000.0]}, index=dates)
        usdjpy = pd.Series([150.0, 150.0], index=dates)

        dash = engine.compute_dashboard(doc, [], prices, usdjpy, is_demo=True)
        self.assertEqual(dash["players"]["rico"]["cashJpy"], 100350)
        self.assertEqual(dash["players"]["rico"]["dividendsJpy"], 350)
        self.assertIsNone(dash["scoreboard"]["dailyMover"])

    def test_18_same_day_seq_overrides_empty_or_unpadded_time(self):
        # seq order must win even when SELL has empty executedAt or '10:15' vs '9:30'
        doc = make_battle_doc(
            trades=[
                {"id": "b1", "seq": 1, "executedAt": "09:30", "playerId": "sogo", "date": "2026-10-01", "side": "BUY", "assetType": "JP_STOCK", "ticker": "7203.T", "name": "トヨタ", "shares": 10, "price": 1000, "currency": "JPY"},
                {"id": "s1", "seq": 2, "executedAt": "", "playerId": "sogo", "date": "2026-10-01", "side": "SELL", "assetType": "JP_STOCK", "ticker": "7203.T", "name": "トヨタ", "shares": 10, "price": 1100, "currency": "JPY"},
                {"id": "b2", "seq": 3, "executedAt": "9:30", "playerId": "rico", "date": "2026-10-02", "side": "BUY", "assetType": "JP_STOCK", "ticker": "7203.T", "name": "トヨタ", "shares": 5, "price": 1000, "currency": "JPY"},
                {"id": "s2", "seq": 4, "executedAt": "10:15", "playerId": "rico", "date": "2026-10-02", "side": "SELL", "assetType": "JP_STOCK", "ticker": "7203.T", "name": "トヨタ", "shares": 5, "price": 1200, "currency": "JPY"},
            ]
        )
        dates = pd.bdate_range("2026-10-01", "2026-10-02")
        prices = pd.DataFrame({"7203.T": [900.0, 900.0]}, index=dates)
        usdjpy = pd.Series([150.0, 150.0], index=dates)

        dash = engine.compute_dashboard(doc, [], prices, usdjpy, is_demo=True)
        self.assertEqual(dash["players"]["sogo"]["totalEquityJpy"], 101000)
        self.assertEqual(dash["players"]["rico"]["totalEquityJpy"], 101000)
        self.assertEqual(dash["meta"]["warnings"], [])

    def test_19_buy_sell_amount_jpy_and_fee_match_recent_trades(self):
        doc = make_battle_doc(
            trades=[
                {"id": "us1", "seq": 1, "playerId": "sogo", "date": "2026-10-01", "side": "BUY", "assetType": "US_STOCK", "ticker": "NVDA", "name": "NVIDIA", "shares": 1, "price": 100.0, "currency": "USD", "fxRate": 150.0, "feeJpy": 0, "amountJpy": 15500},
                {"id": "jp1", "seq": 2, "playerId": "rico", "date": "2026-10-01", "side": "BUY", "assetType": "JP_STOCK", "ticker": "7203.T", "name": "トヨタ", "shares": 10, "price": 1000, "currency": "JPY", "feeJpy": 500},
                {"id": "jp2", "seq": 3, "playerId": "rico", "date": "2026-10-02", "side": "SELL", "assetType": "JP_STOCK", "ticker": "7203.T", "name": "トヨタ", "shares": 5, "price": 1100, "currency": "JPY", "feeJpy": 200},
            ]
        )
        dates = pd.bdate_range("2026-10-01", "2026-10-02")
        prices = pd.DataFrame({"NVDA": [100.0, 100.0], "7203.T": [1000.0, 1100.0]}, index=dates)
        usdjpy = pd.Series([150.0, 150.0], index=dates)

        dash = engine.compute_dashboard(doc, [], prices, usdjpy, is_demo=True)
        self.assertEqual(dash["players"]["sogo"]["cashJpy"], 100000 - 15500)
        self.assertEqual(dash["players"]["rico"]["cashJpy"], 100000 - 10500 + 5300)
        by_id = {tr["id"]: tr for tr in dash["recentTrades"]}
        self.assertEqual(by_id["us1"]["totalJpy"], 15500)
        self.assertEqual(by_id["jp1"]["totalJpy"], 10500)
        self.assertEqual(by_id["jp2"]["totalJpy"], 5300)

    def test_20_post_end_date_freezes_season_and_rejects_late_trade(self):
        doc = make_battle_doc(
            start_date="2026-12-30",
            end_date="2026-12-31",
            trades=[
                {"id": "b1", "seq": 1, "playerId": "sogo", "date": "2026-12-30", "side": "BUY", "assetType": "JP_STOCK", "ticker": "7203.T", "name": "トヨタ", "shares": 10, "price": 1000, "currency": "JPY"},
            ],
        )
        dates = pd.bdate_range("2026-12-30", "2027-01-05")
        prices = pd.DataFrame({"7203.T": [1000.0, 1200.0, 1200.0, 800.0, 800.0]}, index=dates)
        usdjpy = pd.Series([150.0] * len(dates), index=dates)

        dash = engine.compute_dashboard(doc, [], prices, usdjpy, is_demo=True)
        self.assertEqual(dash["meta"]["asOfDate"], "2026-12-31")
        self.assertTrue(dash["meta"]["isFinished"])
        self.assertEqual(dash["meta"]["daysRemaining"], 0)
        self.assertEqual(dash["players"]["sogo"]["totalEquityJpy"], 102000)
        self.assertEqual(dash["scoreboard"]["leaderId"], "sogo")

        late_doc = make_battle_doc(
            start_date="2026-12-30",
            end_date="2026-12-31",
            trades=[
                {"id": "late1", "seq": 1, "playerId": "rico", "date": "2027-01-04", "side": "BUY", "assetType": "JP_STOCK", "ticker": "7203.T", "shares": 1, "price": 1000, "currency": "JPY"},
            ],
        )
        with self.assertRaises(ValueError):
            engine.validate_and_normalize_trades(late_doc)

    def test_21_strict_ledger_check_and_week_change(self):
        bad_doc = make_battle_doc(
            trades=[
                {"id": "b1", "seq": 1, "playerId": "sogo", "date": "2026-10-01", "side": "BUY", "assetType": "JP_STOCK", "ticker": "7203.T", "name": "トヨタ", "shares": 50, "price": 2500, "currency": "JPY"},
            ]
        )
        errors = engine.check_ledger_integrity(bad_doc)
        self.assertTrue(len(errors) == 1)

        dates = pd.bdate_range("2026-10-01", "2026-10-12")
        prices = pd.DataFrame({"7203.T": [2000.0] * 2 + [2100.0] * (len(dates) - 3) + [2250.0]}, index=dates)
        usdjpy = pd.Series([150.0] * len(dates), index=dates)
        good_doc = make_battle_doc(
            trades=[
                {"id": "b1", "seq": 1, "playerId": "sogo", "date": "2026-10-01", "side": "BUY", "assetType": "JP_STOCK", "ticker": "7203.T", "name": "トヨタ", "shares": 10, "price": 2000, "currency": "JPY"},
            ]
        )
        self.assertEqual(engine.check_ledger_integrity(good_doc), [])
        dash = engine.compute_dashboard(good_doc, [], prices, usdjpy, is_demo=True)
        h = dash["players"]["sogo"]["holdings"][0]
        # Oct 12 - 7d = Oct 5 (price 2100); latest price 2250 => 10 * (2250 - 2100) = +1500
        self.assertEqual(h["weekChangeJpy"], 1500)

        jump_series = pd.Series([2000.0, 1000.0], index=pd.bdate_range("2026-10-01", "2026-10-02"))
        self.assertIsNotNone(engine.detect_unrecorded_split_jumps("7974.T", jump_series))
        self.assertIsNone(engine.detect_unrecorded_split_jumps("7974.T", jump_series, {"2026-10-02"}))

    def test_22_usd_buy_amount_jpy_derives_fx_rate(self):
        doc = make_battle_doc(
            trades=[
                {"id": "u1", "seq": 1, "playerId": "sogo", "date": "2026-10-01", "side": "BUY", "assetType": "US_STOCK", "ticker": "NVDA", "name": "NVIDIA", "shares": 1, "price": 100.0, "currency": "USD", "amountJpy": 15500}
            ]
        )
        dates = pd.bdate_range("2026-10-01", "2026-10-02")
        prices = pd.DataFrame({"NVDA": [100.0, 100.0]}, index=dates)
        usdjpy = pd.Series([150.0, 150.0], index=dates)

        self.assertEqual(engine.check_ledger_integrity(doc), [])
        dash = engine.compute_dashboard(doc, [], prices, usdjpy, is_demo=True)
        tr = dash["recentTrades"][0]
        self.assertEqual(tr["fxRate"], 155.0)
        self.assertEqual(tr["totalJpy"], 15500)
        self.assertEqual(dash["players"]["sogo"]["cashJpy"], 84500)

    def test_23_amount_jpy_sanity_rejects_usd_as_jpy_and_excess_fee(self):
        usd_as_jpy = make_battle_doc(
            trades=[
                {"id": "u_bad", "seq": 1, "playerId": "sogo", "date": "2026-10-01", "side": "BUY", "assetType": "US_STOCK", "ticker": "NVDA", "shares": 1, "price": 100.0, "currency": "USD", "fxRate": 150.0, "amountJpy": 100}
            ]
        )
        with self.assertRaises(ValueError):
            engine.validate_and_normalize_trades(usd_as_jpy)

        fee_gt_amt = make_battle_doc(
            trades=[
                {"id": "u_fee", "seq": 1, "playerId": "sogo", "date": "2026-10-01", "side": "BUY", "assetType": "US_STOCK", "ticker": "NVDA", "shares": 1, "price": 100.0, "currency": "USD", "feeJpy": 20000, "amountJpy": 15000}
            ]
        )
        with self.assertRaises(ValueError):
            engine.validate_and_normalize_trades(fee_gt_amt)

        jpy_deviation = make_battle_doc(
            trades=[
                {"id": "j_bad", "seq": 1, "playerId": "rico", "date": "2026-10-01", "side": "BUY", "assetType": "JP_STOCK", "ticker": "7203.T", "shares": 10, "price": 2000, "currency": "JPY", "amountJpy": 2000}
            ]
        )
        with self.assertRaises(ValueError):
            engine.validate_and_normalize_trades(jpy_deviation)

    def test_24_weekend_trade_and_weekend_end_date_included(self):
        # Saturday Dec 26 trade inside a battle ending Saturday Dec 26 must be included
        doc = make_battle_doc(
            start_date="2026-12-21",
            end_date="2026-12-26",
            trades=[
                {"id": "w1", "seq": 1, "playerId": "sogo", "date": "2026-12-26", "side": "BUY", "assetType": "US_STOCK", "ticker": "NVDA", "name": "NVIDIA", "shares": 1, "price": 100.0, "currency": "USD", "fxRate": 150.0}
            ],
        )
        dates = engine._resolve_date_index("2026-12-21", "2026-12-26")
        prices = pd.DataFrame({"NVDA": [110.0] * len(dates)}, index=dates)
        usdjpy = pd.Series([150.0] * len(dates), index=dates)

        dash = engine.compute_dashboard(doc, [], prices, usdjpy, is_demo=True, eval_date="2026-12-26")
        self.assertEqual(dash["meta"]["activeTradesCount"], 1)
        self.assertEqual(dash["meta"]["warnings"], [])
        self.assertTrue(dash["meta"]["isFinished"])
        self.assertEqual(dash["players"]["sogo"]["cashJpy"], 85000)
        self.assertEqual(dash["players"]["sogo"]["totalEquityJpy"], 101500)

    def test_25_duplicate_seq_unowned_split_and_jpy_fx_rejected(self):
        dup_seq = make_battle_doc(
            trades=[
                {"id": "t1", "seq": 1, "playerId": "sogo", "date": "2026-10-01", "side": "BUY", "assetType": "JP_STOCK", "ticker": "7203.T", "shares": 1, "price": 2000, "currency": "JPY"},
                {"id": "t2", "seq": 1, "playerId": "rico", "date": "2026-10-01", "side": "BUY", "assetType": "JP_STOCK", "ticker": "6758.T", "shares": 1, "price": 2000, "currency": "JPY"},
            ]
        )
        with self.assertRaises(ValueError):
            engine.validate_and_normalize_trades(dup_seq)

        bad_jpy_fx = make_battle_doc(
            trades=[
                {"id": "t3", "seq": 1, "playerId": "sogo", "date": "2026-10-01", "side": "BUY", "assetType": "JP_STOCK", "ticker": "7203.T", "shares": 1, "price": 2000, "currency": "JPY", "fxRate": 150.0},
            ]
        )
        with self.assertRaises(ValueError):
            engine.validate_and_normalize_trades(bad_jpy_fx)

        unowned_split = make_battle_doc(
            trades=[
                {"id": "sp1", "seq": 1, "playerId": "sogo", "date": "2026-10-01", "side": "SPLIT", "assetType": "JP_STOCK", "ticker": "7974.T", "name": "任天堂", "splitRatio": 2.0, "currency": "JPY"},
            ]
        )
        errs = engine.check_ledger_integrity(unowned_split)
        self.assertTrue(len(errs) == 1)

    def test_26_price_cache_retains_over_180_days(self):
        dates = pd.bdate_range("2026-01-01", periods=220)
        full_idx = pd.date_range(dates[0], dates[-1], freq="D")
        live = pd.Series([1000.0 + i for i in range(len(dates))], index=dates)
        _, updated, _, _ = engine.resolve_market_series_from_cache(
            sym="7203.T",
            dates=dates,
            full_idx=full_idx,
            live_series=live,
            cached_entry=None,
        )
        self.assertEqual(len(updated["history"]), 220)
        self.assertIn(dates[0].strftime("%Y-%m-%d"), updated["history"])

    def test_27_cancelled_trade_bypasses_seq_and_amount_checks(self):
        doc = make_battle_doc(
            trades=[
                {
                    "id": "bad_cancelled",
                    "seq": 1,
                    "status": "CANCELLED",
                    "playerId": "sogo",
                    "date": "2026-10-01",
                    "side": "BUY",
                    "assetType": "US_STOCK",
                    "ticker": "NVDA",
                    "shares": 1,
                    "price": 100.0,
                    "currency": "USD",
                    "amountJpy": 100,
                },
                {
                    "id": "fixed_active",
                    "seq": 1,
                    "status": "ACTIVE",
                    "playerId": "sogo",
                    "date": "2026-10-01",
                    "side": "BUY",
                    "assetType": "US_STOCK",
                    "ticker": "NVDA",
                    "name": "NVIDIA",
                    "shares": 1,
                    "price": 100.0,
                    "currency": "USD",
                    "amountJpy": 15000,
                },
            ]
        )
        self.assertEqual(engine.check_ledger_integrity(doc), [])
        dates = pd.bdate_range("2026-10-01", "2026-10-02")
        prices = pd.DataFrame({"NVDA": [100.0, 100.0]}, index=dates)
        usdjpy = pd.Series([150.0, 150.0], index=dates)
        dash = engine.compute_dashboard(doc, [], prices, usdjpy, is_demo=True)
        self.assertEqual(dash["meta"]["activeTradesCount"], 1)
        self.assertEqual(dash["players"]["sogo"]["cashJpy"], 85000)

    def test_28_missing_or_null_trades_key_rejected(self):
        base = make_battle_doc()["battle"]
        with self.assertRaises(ValueError):
            engine.validate_and_normalize_trades({"battle": base})
        with self.assertRaises(ValueError):
            engine.validate_and_normalize_trades({"battle": base, "trades": None})

    def test_29_fetch_mismatch_preserves_cached_history(self):
        with tempfile.TemporaryDirectory() as tmpdir:
            cache_path = Path(tmpdir) / "price_cache.json"
            cache_path.write_text(
                json.dumps(
                    {
                        "updatedAt": "2026-10-02T16:00:00+09:00",
                        "symbols": {
                            "7974.T": {
                                "price": 2000.0,
                                "asOf": "2026-10-02",
                                "history": {"2026-10-01": 2000.0, "2026-10-02": 2000.0},
                            },
                            "USDJPY=X": {
                                "price": 150.0,
                                "asOf": "2026-10-02",
                                "history": {"2026-10-01": 150.0, "2026-10-02": 150.0},
                            },
                        },
                    }
                ),
                encoding="utf-8",
            )
            dates = pd.bdate_range("2026-10-01", "2026-10-05")
            cols = pd.MultiIndex.from_product([["7974.T", "USDJPY=X"], ["Close", "Stock Splits"]])
            df = pd.DataFrame(
                [
                    [1000.0, 0.0, 150.0, 0.0],
                    [1000.0, 0.0, 150.0, 0.0],
                    [1000.0, 0.0, 150.0, 0.0],
                ],
                index=dates,
                columns=cols,
            )
            fake_yf = types.SimpleNamespace(download=lambda **kwargs: df, Ticker=lambda sym: types.SimpleNamespace(history=lambda **kwargs: pd.DataFrame()))
            with mock.patch.dict(sys.modules, {"yfinance": fake_yf}):
                prices, _, warns, _ = engine.fetch_live_market_data(
                    ["7974.T"], "2026-10-01", "2026-10-05", cache_path=cache_path
                )
            self.assertEqual(float(prices.loc[pd.Timestamp("2026-10-01"), "7974.T"]), 2000.0)
            saved = json.loads(cache_path.read_text(encoding="utf-8"))
            self.assertEqual(saved["symbols"]["7974.T"]["history"]["2026-10-01"], 2000.0)
            self.assertTrue(any("キャッシュ上書きを停止" in w for w in warns))

    def test_30_fx_amount_divergence_and_absurd_sell_fee_rejected(self):
        fx_div = make_battle_doc(
            trades=[
                {"id": "f1", "seq": 1, "playerId": "sogo", "date": "2026-10-01", "side": "BUY", "assetType": "US_STOCK", "ticker": "NVDA", "shares": 1, "price": 100.0, "currency": "USD", "fxRate": 150.0, "amountJpy": 25000}
            ]
        )
        with self.assertRaises(ValueError):
            engine.validate_and_normalize_trades(fx_div)

        absurd_fee = make_battle_doc(
            trades=[
                {"id": "s1", "seq": 1, "playerId": "sogo", "date": "2026-10-01", "side": "SELL", "assetType": "US_STOCK", "ticker": "NVDA", "shares": 1, "price": 100.0, "currency": "USD", "feeJpy": 14900, "amountJpy": 100}
            ]
        )
        with self.assertRaises(ValueError):
            engine.validate_and_normalize_trades(absurd_fee)

    def test_31_strict_types_asset_currency_brkb_and_tz_unadj(self):
        self.assertEqual(engine.normalize_ticker("BRK.B", "US_STOCK", "USD"), "BRK-B")

        for bad_tr in [
            {"id": "t1", "seq": 1.9, "playerId": "sogo", "date": "2026-10-01", "side": "BUY", "assetType": "JP_STOCK", "ticker": "7203.T", "shares": 1, "price": 2000, "currency": "JPY"},
            {"id": "t2", "seq": True, "playerId": "sogo", "date": "2026-10-01", "side": "BUY", "assetType": "JP_STOCK", "ticker": "7203.T", "shares": 1, "price": 2000, "currency": "JPY"},
            {"id": "t3", "seq": 1, "playerId": "sogo", "date": "2026-10-01", "side": "BUY", "assetType": "JP_STOCK", "ticker": "7203.T", "shares": True, "price": 2000, "currency": "JPY"},
            {"id": "t4", "seq": 1, "playerId": "sogo", "date": "2026-10-01", "side": "BUY", "assetType": "JP_STOCK", "ticker": "7203", "shares": 1, "price": 2000, "currency": "USD", "fxRate": 150.0},
            {"id": "t5", "seq": 1, "playerId": "sogo", "date": "2026-10-01", "side": "DIVIDEND", "assetType": "US_STOCK", "ticker": "AAPL", "shares": 1, "price": 1.0, "currency": "USD"},
        ]:
            with self.assertRaises(ValueError):
                engine.validate_and_normalize_trades(make_battle_doc(trades=[bad_tr]))

        idx_naive = pd.DatetimeIndex(["2026-10-01", "2026-10-02", "2026-10-05"])
        idx_tz = pd.DatetimeIndex(["2026-10-01", "2026-10-02", "2026-10-05"], tz="UTC")
        res = engine.unadjust_close_for_splits(
            pd.Series([1000.0, 1000.0, 1000.0], index=idx_naive),
            pd.Series([0.0, 0.0, 2.0], index=idx_tz),
        )
        self.assertEqual(list(res.values), [2000.0, 2000.0, 1000.0])

    def test_32_pwa_asset_versions_and_sw_shell_consistent(self):
        idx_html = (ROOT / "index.html").read_text(encoding="utf-8")
        css_m = re.search(r"styles\.css\?v=(\d+)", idx_html)
        js_m = re.search(r"app\.js\?v=(\d+)", idx_html)
        self.assertIsNotNone(css_m)
        self.assertIsNotNone(js_m)
        ver = css_m.group(1)
        self.assertEqual(js_m.group(1), ver)

        for js_file in (ROOT / "assets" / "js").rglob("*.js"):
            txt = js_file.read_text(encoding="utf-8")
            for m in re.finditer(r"from\s+['\"]([^'\"]+)['\"]", txt):
                spec = m.group(1)
                if spec.startswith("."):
                    self.assertTrue(spec.endswith(f"?v={ver}"), f"{js_file.name}: {spec} != ?v={ver}")

        sw_txt = (ROOT / "sw.js").read_text(encoding="utf-8")
        self.assertIn(f"stock-battle-v{ver}", sw_txt)
        cfg_txt = (ROOT / "assets" / "js" / "config.js").read_text(encoding="utf-8")
        self.assertIn(f"appVersion: {ver},", cfg_txt)
        shell_block = sw_txt.split("SHELL_ASSETS = [")[1].split("];")[0]
        for m in re.finditer(r"'([^']+)'", shell_block):
            entry = m.group(1)
            if "?v=" in entry:
                self.assertTrue(entry.endswith(f"?v={ver}"), f"sw.js entry mismatch: {entry}")
            rel = entry.split("?")[0].lstrip("./")
            if rel:
                self.assertTrue((ROOT / rel).exists(), f"Missing sw.js asset: {rel}")

        chart_txt = (ROOT / "assets" / "js" / "components" / "performanceChart.js").read_text(encoding="utf-8")
        self.assertEqual(chart_txt.count("readoutEl.addEventListener('click'"), 1)

    def test_33_future_start_date_preseason_live_fetch_succeeds(self):
        with tempfile.TemporaryDirectory() as tmpdir:
            cache_path = Path(tmpdir) / "price_cache.json"
            dates_fx = pd.to_datetime(["2026-12-18", "2026-12-21", "2026-12-22"])
            cols = pd.MultiIndex.from_product([["USDJPY=X"], ["Close"]])
            df = pd.DataFrame([[154.5], [154.5], [154.5]], index=dates_fx, columns=cols)
            fake_yf = types.SimpleNamespace(
                download=lambda **kwargs: df,
                Ticker=lambda sym: types.SimpleNamespace(history=lambda **kwargs: pd.DataFrame()),
            )
            with mock.patch.dict(sys.modules, {"yfinance": fake_yf}):
                prices, usdjpy, warns, _ = engine.fetch_live_market_data(
                    [], "2027-01-01", "2026-12-22", cache_path=cache_path
                )

            self.assertEqual(list(usdjpy.index), [pd.Timestamp("2027-01-01")])
            self.assertEqual(float(usdjpy.iloc[0]), 154.5)
            self.assertEqual(warns, [])

            doc = make_battle_doc(start_date="2027-01-01", end_date="2027-03-31", trades=[])
            dash = engine.compute_dashboard(
                doc, [], prices, usdjpy, is_demo=False, as_of_map={"USDJPY=X": "2026-12-22"}, eval_date="2026-12-22"
            )
            self.assertEqual(dash["meta"]["activeTradesCount"], 0)
            self.assertTrue(dash["meta"]["isPreSeason"])
            self.assertEqual(dash["meta"]["daysUntilStart"], 10)
            self.assertEqual(dash["meta"]["daysElapsed"], 0)
            self.assertEqual(dash["meta"]["daysRemaining"], 90)
            self.assertEqual(dash["meta"]["asOfDate"], "2026-12-22")
            self.assertIsNone(dash["meta"]["priceSources"]["jpStockAsOf"])
            self.assertIsNone(dash["meta"]["priceSources"]["usStockAsOf"])
            self.assertFalse(dash["meta"]["isFinished"])
            self.assertEqual(dash["players"]["sogo"]["totalEquityJpy"], 100000)
            self.assertEqual(dash["players"]["rico"]["totalEquityJpy"], 100000)

    def test_34_live_final_day_not_premature_and_holiday_gap_and_tse_new_codes(self):
        self.assertEqual(engine.normalize_ticker("298A", "JP_STOCK", "JPY"), "298A.T")
        self.assertEqual(engine.normalize_ticker("1A0A", "JP_STOCK", "JPY"), "1A0A.T")

        doc = make_battle_doc(
            start_date="2027-03-30",
            end_date="2027-03-31",
            trades=[
                {"id": "t1", "seq": 1, "playerId": "sogo", "date": "2027-03-30", "side": "BUY", "assetType": "JP_STOCK", "ticker": "7203.T", "name": "トヨタ", "shares": 10, "price": 2000, "currency": "JPY"},
            ],
        )
        dates = pd.bdate_range("2027-03-30", "2027-03-31")
        prices = pd.DataFrame({"7203.T": [2000.0, 2100.0]}, index=dates)
        usdjpy = pd.Series([150.0, 150.0], index=dates)

        # On 2027-03-31 itself in live mode, battle is in its final day (daysRemaining=0, isFinished=False)
        dash_final_day = engine.compute_dashboard(
            doc, [], prices, usdjpy, is_demo=False,
            as_of_map={"7203.T": "2027-03-30", "USDJPY=X": "2027-03-31"},
            eval_date="2027-03-31",
        )
        self.assertFalse(dash_final_day["meta"]["isFinished"])
        self.assertEqual(dash_final_day["meta"]["daysRemaining"], 0)
        self.assertEqual(dash_final_day["meta"]["priceSources"]["jpStockAsOf"], "2027-03-30")
        self.assertIsNone(dash_final_day["meta"]["priceSources"]["usStockAsOf"])

        # On 2027-04-01 in live mode (after US close), battle finalizes
        dash_settled = engine.compute_dashboard(
            doc, [], prices, usdjpy, is_demo=False,
            as_of_map={"7203.T": "2027-03-31", "USDJPY=X": "2027-03-31"},
            eval_date="2027-04-01",
        )
        self.assertTrue(dash_settled["meta"]["isFinished"])
        self.assertEqual(dash_settled["meta"]["daysRemaining"], 0)

        # 5-day New Year's gap (Dec 30 -> Jan 4) must NOT trigger false stale warning, while 8-day gap DOES
        ny_dates = pd.DatetimeIndex([pd.Timestamp("2027-01-01"), pd.Timestamp("2027-01-04")])
        full_ny = pd.date_range("2026-12-20", "2027-01-04", freq="D")
        live_ny = pd.Series([2800.0], index=pd.DatetimeIndex([pd.Timestamp("2026-12-30")]))
        _, _, _, flag_5d = engine.resolve_market_series_from_cache("7203.T", ny_dates, full_ny, live_ny, None)
        self.assertIsNone(flag_5d)

        stale_dates = pd.DatetimeIndex([pd.Timestamp("2027-01-08")])
        full_stale = pd.date_range("2026-12-20", "2027-01-08", freq="D")
        _, _, _, flag_9d = engine.resolve_market_series_from_cache("7203.T", stale_dates, full_stale, live_ny, None)
        self.assertEqual(flag_9d, "stale")


    def test_35_calendar_progress_during_new_year_market_holidays(self):
        doc = make_battle_doc(start_date="2027-01-01", end_date="2027-03-31")
        dates = pd.DatetimeIndex(["2027-01-01"])
        prices = pd.DataFrame(index=dates)
        fx = pd.Series([150.0], index=dates)
        for date, elapsed, remaining in [
            ("2026-12-31", 0, 90),
            ("2027-01-01", 1, 89),
            ("2027-01-02", 2, 88),
            ("2027-01-03", 3, 87),
        ]:
            with self.subTest(date=date):
                dash = engine.compute_dashboard(doc, [], prices, fx, is_demo=False, eval_date=date)
                self.assertEqual(dash["meta"]["daysElapsed"], elapsed)
                self.assertEqual(dash["meta"]["daysRemaining"], remaining)
                self.assertFalse(dash["meta"]["isFinished"])
                for player in dash["players"].values():
                    self.assertEqual(player["totalEquityJpy"], 100000)


if __name__ == "__main__":
    unittest.main()
