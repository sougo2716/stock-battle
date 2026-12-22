#!/usr/bin/env python3
"""
Reset battle data to a clean Day-0 Season state (0 trades, 0 reports, ¥100,000 each).

Usage:
  python scripts/init_battle.py --start 2026-12-22 --end 2027-03-31
"""

from __future__ import annotations

import argparse
import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import update_prices as engine  # noqa: E402

JST = timezone(timedelta(hours=9))
ROOT_DIR = Path(__file__).resolve().parent.parent


def main() -> None:
    today_jst = datetime.now(JST).strftime("%Y-%m-%d")
    default_end = (datetime.now(JST) + timedelta(days=90)).strftime("%Y-%m-%d")

    parser = argparse.ArgumentParser(description="Initialize a fresh Day-0 Stock Battle season.")
    parser.add_argument("--start", default=today_jst, help="Season start date (YYYY-MM-DD)")
    parser.add_argument("--end", default=default_end, help="Season end date (YYYY-MM-DD)")
    parser.add_argument("--capital", type=int, default=100000, help="Initial capital in JPY")
    parser.add_argument("--demo-fx", action="store_true", help="Build Day-0 dashboard offline without yfinance")
    args = parser.parse_args()

    fresh_trades = {
        "battle": {
            "title": "SOGO vs RICO",
            "subtitle": f"¥{args.capital:,} STOCK BATTLE",
            "startDate": args.start,
            "endDate": args.end,
            "initialCapitalJpy": args.capital,
            "seasonRules": (
                f"元手{args.capital:,}円で{args.end}時点の総資産（評価額＋買付余力）を競うバトル。"
                "米国株は円貨決済（売却時円換算）ルール、同点時は引き分け。"
            ),
            "players": [
                {"id": "sogo", "name": "Sogo", "color": "#0EA5E9", "style": "未設定"},
                {"id": "rico", "name": "Rico", "color": "#EC4899", "style": "未設定"},
            ],
        },
        "trades": [],
    }

    cache_path = ROOT_DIR / "data" / "price_cache.json"
    if cache_path.exists():
        cache_path.unlink()
        print(f"Cleared stale price cache: {cache_path}")

    engine.atomic_write_json(ROOT_DIR / "data" / "trades.json", fresh_trades)
    engine.atomic_write_json(ROOT_DIR / "data" / "reports.json", [])

    warnings: list[str] = []
    as_of_map: dict[str, str] = {}
    if args.demo_fx:
        prices, usdjpy = engine.build_demo_market_data([], args.start, args.start)
    else:
        try:
            prices, usdjpy, warnings, as_of_map = engine.fetch_live_market_data([], args.start, args.start)
        except Exception as exc:
            print(f"[info] Live FX unavailable ({exc}); initializing Day-0 dashboard with offline FX baseline.")
            prices, usdjpy = engine.build_demo_market_data([], args.start, args.start)

    dash = engine.compute_dashboard(
        fresh_trades,
        [],
        prices,
        usdjpy,
        is_demo=False,
        warnings=warnings,
        as_of_map=as_of_map,
        eval_date=args.start,
    )
    engine.atomic_write_json(ROOT_DIR / "data" / "dashboard.json", dash)
    print(f"Initialized fresh Day-0 battle ({args.start} -> {args.end}, ¥{args.capital:,} each)")


if __name__ == "__main__":
    main()
