#!/usr/bin/env python3
"""
Sogo vs Rico Stock Battle — Production-Hardened Portfolio Valuation Engine.

Reads:
  - data/trades.json
  - data/reports.json (optional)
  - data/price_cache.json (date-keyed per-symbol price history fallback)

Modes:
  - Default (live): Fetches real prices & USD/JPY from Yahoo Finance via yfinance.
    Never overwrites live data with fake demo prices. Preserves historical daily
    prices in data/price_cache.json and falls back provisionally to execution price
    for mistyped/unpriced new tickers so one typo never freezes the entire battle.
  - --demo: Uses deterministic offline market trajectories for prototyping.
  - --sync-reports-only: Updates reports & updatedAt in data/dashboard.json from
    data/reports.json without modifying market prices.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import math
import os
import re
import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any

import numpy as np
import pandas as pd

JST = timezone(timedelta(hours=9))
ROOT_DIR = Path(__file__).resolve().parent.parent
TRADES_PATH = ROOT_DIR / "data" / "trades.json"
REPORTS_PATH = ROOT_DIR / "data" / "reports.json"
PRICE_CACHE_PATH = ROOT_DIR / "data" / "price_cache.json"
OUTPUT_PATH = ROOT_DIR / "data" / "dashboard.json"

SCHEMA_VERSION = 3
DATE_RE = re.compile(r"^\d{4}-\d{2}-\d{2}$")
JP_BARE_CODE_RE = re.compile(r"^(?:\d{4}|\d{3}[A-Za-z]|\d[A-Za-z]\d[0-9A-Za-z])$")
VALID_SIDES = {"BUY", "SELL", "DIVIDEND", "SPLIT"}
VALID_CURRENCIES = {"JPY", "USD"}
VALID_ASSET_TYPES = {"JP_STOCK", "US_STOCK", "ETF"}
MIN_USDJPY = 50.0
MAX_USDJPY = 300.0


def load_json(path: Path, default: Any) -> Any:
    if not path.exists():
        return default
    with path.open("r", encoding="utf-8") as f:
        return json.load(f)


def atomic_write_json(path: Path, payload: Any) -> None:
    """Write JSON atomically via temp file + fsync + os.replace."""
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp_path = path.with_suffix(path.suffix + ".tmp")
    serialized = json.dumps(payload, ensure_ascii=False, indent=2, allow_nan=False) + "\n"
    with tmp_path.open("w", encoding="utf-8", newline="\n") as f:
        f.write(serialized)
        f.flush()
        os.fsync(f.fileno())
    os.replace(tmp_path, path)


def normalize_ticker(ticker: str, asset_type: str = "", currency: str = "") -> str:
    """Normalize TSE codes (e.g. 7203, 130A -> .T) and US class shares (e.g. BRK.B -> BRK-B)."""
    raw = str(ticker or "").strip().upper()
    if not raw:
        return raw
    is_jp = asset_type == "JP_STOCK" or (asset_type == "ETF" and currency == "JPY") or (currency == "JPY" and asset_type != "US_STOCK")
    if is_jp and JP_BARE_CODE_RE.match(raw) and not raw.endswith(".T"):
        return f"{raw}.T"
    if not is_jp and re.match(r"^[A-Z]+\.[A-Z]$", raw):
        return raw.replace(".", "-")
    return raw


def _ensure_finite(val: Any, field: str, trade_id: str) -> float:
    if isinstance(val, bool):
        raise ValueError(f"Trade {trade_id}: '{field}' must be numeric, not bool (got {val!r})")
    try:
        num = float(val)
    except (TypeError, ValueError) as exc:
        raise ValueError(f"Trade {trade_id}: '{field}' must be numeric (got {val!r})") from exc
    if not math.isfinite(num):
        raise ValueError(f"Trade {trade_id}: '{field}' must be finite (got {val!r})")
    return num


def _ensure_int(val: Any, field: str, trade_id: str) -> int:
    if isinstance(val, bool):
        raise ValueError(f"Trade {trade_id}: '{field}' must be an integer, not bool (got {val!r})")
    if isinstance(val, int):
        return val
    if isinstance(val, float) and math.isfinite(val) and val.is_integer():
        return int(val)
    if isinstance(val, str) and re.match(r"^-?\d+$", val.strip()):
        return int(val.strip())
    raise ValueError(f"Trade {trade_id}: '{field}' must be an integer (got {val!r})")


def validate_and_normalize_trades(trades_doc: dict[str, Any]) -> dict[str, Any]:
    """Validate battle config and normalize all trade entries cleanly."""
    if not isinstance(trades_doc, dict) or "battle" not in trades_doc:
        raise ValueError("trades.json must contain a 'battle' object.")

    battle = dict(trades_doc["battle"])
    start_date = str(battle.get("startDate", "")).strip()
    if not DATE_RE.match(start_date):
        raise ValueError(f"Invalid battle.startDate: {start_date!r}")
    datetime.strptime(start_date, "%Y-%m-%d")

    end_date = str(battle.get("endDate", "")).strip()
    if end_date:
        if not DATE_RE.match(end_date):
            raise ValueError(f"Invalid battle.endDate: {end_date!r}")
        datetime.strptime(end_date, "%Y-%m-%d")
        if end_date < start_date:
            raise ValueError(f"battle.endDate ({end_date}) cannot precede battle.startDate ({start_date}).")

    initial_capital = _ensure_finite(battle.get("initialCapitalJpy", 100000), "initialCapitalJpy", "battle")
    if initial_capital <= 0:
        raise ValueError("battle.initialCapitalJpy must be positive.")

    players = battle.get("players", [])
    player_ids = {p.get("id") for p in players if isinstance(p, dict) and p.get("id")}
    if "sogo" not in player_ids or "rico" not in player_ids:
        raise ValueError("battle.players must include both 'sogo' and 'rico'.")

    raw_trades = trades_doc.get("trades")
    if not isinstance(raw_trades, list):
        raise ValueError("trades.json must contain a 'trades' list.")

    seen_ids: set[str] = set()
    seen_seqs: set[int] = set()
    normalized_trades: list[dict[str, Any]] = []

    for idx, raw_tr in enumerate(raw_trades):
        if not isinstance(raw_tr, dict):
            raise ValueError(f"Trade at index {idx} must be an object.")
        tr = dict(raw_tr)
        tr_id = str(tr.get("id") or f"trd_idx_{idx}").strip()
        if tr_id in seen_ids:
            raise ValueError(f"Duplicate trade id detected: {tr_id!r}")
        seen_ids.add(tr_id)
        tr["id"] = tr_id

        status = str(tr.get("status", "ACTIVE")).strip().upper()
        if status not in {"ACTIVE", "CANCELLED"}:
            raise ValueError(f"Trade {tr_id}: invalid status {status!r}")
        tr["status"] = status

        # Cancelled entries are preserved purely for audit history; do not block CI on their bad values or seq
        if status == "CANCELLED":
            tr["thesis"] = str(tr.get("thesis") or "").strip()
            normalized_trades.append(tr)
            continue

        pid = str(tr.get("playerId", "")).strip()
        if pid not in player_ids:
            raise ValueError(f"Trade {tr_id}: unknown playerId {pid!r}")
        tr["playerId"] = pid

        tr_date = str(tr.get("date", "")).strip()
        if not DATE_RE.match(tr_date):
            raise ValueError(f"Trade {tr_id}: invalid date {tr_date!r} (expected YYYY-MM-DD)")
        datetime.strptime(tr_date, "%Y-%m-%d")
        if tr_date < start_date:
            raise ValueError(f"Trade {tr_id}: date {tr_date} is before battle startDate {start_date}")
        if end_date and tr_date > end_date:
            raise ValueError(f"Trade {tr_id}: date {tr_date} is after battle endDate {end_date}")
        tr["date"] = tr_date

        side = str(tr.get("side", "")).strip().upper()
        if side not in VALID_SIDES:
            raise ValueError(f"Trade {tr_id}: invalid side {side!r}")
        tr["side"] = side

        currency = str(tr.get("currency", "JPY")).strip().upper()
        if currency not in VALID_CURRENCIES:
            raise ValueError(f"Trade {tr_id}: invalid currency {currency!r}")
        tr["currency"] = currency

        asset_type = str(tr.get("assetType", "US_STOCK" if currency == "USD" else "JP_STOCK")).strip().upper()
        if asset_type not in VALID_ASSET_TYPES:
            raise ValueError(f"Trade {tr_id}: invalid assetType {asset_type!r}")
        if asset_type == "JP_STOCK" and currency != "JPY":
            raise ValueError(f"Trade {tr_id}: JP_STOCK must use currency 'JPY' (got {currency!r}).")
        if asset_type == "US_STOCK" and currency != "USD":
            raise ValueError(f"Trade {tr_id}: US_STOCK must use currency 'USD' (got {currency!r}).")
        tr["assetType"] = asset_type

        ticker = normalize_ticker(tr.get("ticker", ""), asset_type=asset_type, currency=currency)
        if not ticker:
            raise ValueError(f"Trade {tr_id}: ticker is required.")
        tr["ticker"] = ticker
        tr["name"] = str(tr.get("name") or ticker).strip()

        seq = _ensure_int(tr.get("seq", idx + 1), "seq", tr_id)
        if seq in seen_seqs:
            raise ValueError(f"Trade {tr_id}: duplicate seq {seq} detected.")
        seen_seqs.add(seq)
        tr["seq"] = seq
        tr["executedAt"] = str(tr.get("executedAt") or "").strip()

        if side == "SPLIT":
            split_ratio = _ensure_finite(tr.get("splitRatio", tr.get("shares", 0)), "splitRatio", tr_id)
            if split_ratio <= 0:
                raise ValueError(f"Trade {tr_id}: splitRatio must be > 0.")
            tr["splitRatio"] = split_ratio
            tr["shares"] = split_ratio
            tr["price"] = 0.0
            tr["feeJpy"] = 0.0
        elif side == "DIVIDEND":
            shares = _ensure_finite(tr.get("shares", 0), "shares", tr_id)
            if shares < 0:
                raise ValueError(f"Trade {tr_id}: shares cannot be negative.")
            tr["shares"] = shares
            price = _ensure_finite(tr.get("price", 0), "price", tr_id)
            if price < 0:
                raise ValueError(f"Trade {tr_id}: price cannot be negative.")
            tr["price"] = price
            if tr.get("amountJpy") is not None:
                amt = _ensure_finite(tr["amountJpy"], "amountJpy", tr_id)
                if amt <= 0:
                    raise ValueError(f"Trade {tr_id}: amountJpy must be > 0 for DIVIDEND.")
                tr["amountJpy"] = amt
            elif shares * price <= 0:
                raise ValueError(f"Trade {tr_id}: DIVIDEND requires positive amountJpy or shares*price.")
            fee_jpy = _ensure_finite(tr.get("feeJpy", 0), "feeJpy", tr_id)
            if fee_jpy < 0:
                raise ValueError(f"Trade {tr_id}: feeJpy cannot be negative.")
            tr["feeJpy"] = fee_jpy
            if currency == "USD" and tr.get("amountJpy") is None and tr.get("fxRate") is None:
                raise ValueError(f"Trade {tr_id}: USD DIVIDEND requires amountJpy or fxRate.")
        else:
            # BUY or SELL
            shares = _ensure_finite(tr.get("shares", 0), "shares", tr_id)
            if shares <= 0:
                raise ValueError(f"Trade {tr_id}: shares must be > 0 for {side}.")
            tr["shares"] = shares

            price = _ensure_finite(tr.get("price", 0), "price", tr_id)
            if price <= 0:
                raise ValueError(f"Trade {tr_id}: price must be > 0 for {side}.")
            tr["price"] = price

            fee_jpy = _ensure_finite(tr.get("feeJpy", 0), "feeJpy", tr_id)
            if fee_jpy < 0:
                raise ValueError(f"Trade {tr_id}: feeJpy cannot be negative.")
            tr["feeJpy"] = fee_jpy

            if tr.get("amountJpy") is not None:
                amt = _ensure_finite(tr["amountJpy"], "amountJpy", tr_id)
                if amt <= 0:
                    raise ValueError(f"Trade {tr_id}: amountJpy must be > 0 for {side}.")
                base_jpy = amt - fee_jpy if side == "BUY" else amt + fee_jpy
                if base_jpy <= 0:
                    raise ValueError(
                        f"Trade {tr_id}: net settlement amount after/before fee must be > 0 (amountJpy={amt}, feeJpy={fee_jpy})."
                    )
                if side == "SELL" and fee_jpy >= base_jpy * 0.50:
                    raise ValueError(
                        f"Trade {tr_id}: SELL feeJpy ({fee_jpy}) is abnormally high relative to proceeds ({base_jpy})."
                    )
                native_total = shares * price
                if currency == "JPY":
                    ratio = base_jpy / native_total
                    if not (0.85 <= ratio <= 1.15):
                        raise ValueError(
                            f"Trade {tr_id}: JPY amountJpy ({amt}) deviates too far from shares*price ({native_total})."
                        )
                else:
                    implied_fx = base_jpy / native_total
                    if not (MIN_USDJPY <= implied_fx <= MAX_USDJPY):
                        raise ValueError(
                            f"Trade {tr_id}: implied USD fxRate {implied_fx:.2f} from amountJpy ({amt}) is out of range ({MIN_USDJPY}..{MAX_USDJPY})."
                        )
                    if tr.get("fxRate") is not None:
                        provided_fx = _ensure_finite(tr["fxRate"], "fxRate", tr_id)
                        if provided_fx > 0 and abs(implied_fx - provided_fx) / provided_fx > 0.10:
                            raise ValueError(
                                f"Trade {tr_id}: implied fxRate ({implied_fx:.2f}) from amountJpy deviates >10% from fxRate ({provided_fx})."
                            )
                    else:
                        tr["fxRate"] = round(implied_fx, 2)
                tr["amountJpy"] = amt
            elif side == "SELL" and fee_jpy > 0:
                fx_est = _ensure_finite(tr["fxRate"], "fxRate", tr_id) if (currency == "USD" and tr.get("fxRate") is not None) else (150.0 if currency == "USD" else 1.0)
                gross_est = shares * price * fx_est
                if fee_jpy >= gross_est * 0.50:
                    raise ValueError(
                        f"Trade {tr_id}: SELL feeJpy ({fee_jpy}) is abnormally high relative to proceeds ({gross_est:.0f})."
                    )

        if "fxRate" in tr and tr["fxRate"] is not None:
            fx_rate = _ensure_finite(tr["fxRate"], "fxRate", tr_id)
            if fx_rate <= 0:
                raise ValueError(f"Trade {tr_id}: fxRate must be positive.")
            if currency == "JPY" and abs(fx_rate - 1.0) > 1e-6:
                raise ValueError(f"Trade {tr_id}: JPY trade must have fxRate=1 (got {fx_rate}).")
            if currency == "USD" and not (MIN_USDJPY <= fx_rate <= MAX_USDJPY):
                raise ValueError(
                    f"Trade {tr_id}: USD fxRate {fx_rate} is out of realistic range ({MIN_USDJPY}..{MAX_USDJPY})."
                )
            tr["fxRate"] = fx_rate

        tr["thesis"] = str(tr.get("thesis") or "").strip()
        normalized_trades.append(tr)

    return {
        "battle": battle,
        "trades": normalized_trades,
    }


def _resolve_date_index(start_date: str, end_date: str) -> pd.DatetimeIndex:
    if end_date < start_date:
        end_date = start_date
    dates = pd.bdate_range(start=start_date, end=end_date)
    if len(dates) == 0:
        dates = pd.DatetimeIndex([pd.Timestamp(end_date)])
    return dates


def build_demo_market_data(
    tickers: list[str],
    start_date: str,
    end_date: str,
) -> tuple[pd.DataFrame, pd.Series]:
    """Generate deterministic, realistic daily closing prices and USD/JPY rates."""
    dates = _resolve_date_index(start_date, end_date)
    n = len(dates)
    t = np.linspace(0.0, 1.0, n) if n > 1 else np.array([1.0])

    rng = np.random.default_rng(20261001)
    fx_noise = np.cumsum(rng.normal(0.0, 0.28, n))
    if n > 1:
        fx_noise -= np.linspace(fx_noise[0], fx_noise[-1], n)
    else:
        fx_noise = np.array([0.0])
    usdjpy_vals = 148.8 + 6.6 * (t ** 0.85) + 1.1 * np.sin(t * 3.2 * np.pi) + fx_noise
    usdjpy = pd.Series(np.round(usdjpy_vals, 2), index=dates, name="USDJPY=X")

    if not tickers:
        return pd.DataFrame(index=dates), usdjpy

    specs: dict[str, dict[str, Any]] = {
        "7203.T": {"start": 2635.0, "end": 2945.0, "wave1": 110.0, "wave2": 55.0, "freq1": 2.4, "vol": 14.0, "round_digits": 0},
        "NVDA": {"start": 129.0, "end": 158.8, "wave1": 11.5, "wave2": -4.8, "freq1": 2.8, "vol": 1.45, "round_digits": 2},
        "6857.T": {"start": 8100.0, "end": 9980.0, "wave1": 520.0, "wave2": -340.0, "freq1": 3.1, "vol": 65.0, "round_digits": 0},
        "1489.T": {"start": 2310.0, "end": 2445.0, "wave1": 28.0, "wave2": 12.0, "freq1": 2.0, "vol": 8.0, "round_digits": 0},
        "6758.T": {"start": 2790.0, "end": 3240.0, "wave1": 140.0, "wave2": 70.0, "freq1": 2.1, "vol": 18.0, "round_digits": 0},
        "AAPL": {"start": 226.0, "end": 244.6, "wave1": 5.5, "wave2": 2.8, "freq1": 2.6, "vol": 1.25, "round_digits": 2},
        "7974.T": {"start": 7980.0, "end": 8860.0, "wave1": 260.0, "wave2": -120.0, "freq1": 2.5, "vol": 48.0, "round_digits": 0},
        "VOO": {"start": 522.0, "end": 558.4, "wave1": 7.5, "wave2": 3.2, "freq1": 2.2, "vol": 1.8, "round_digits": 2},
    }

    price_dict: dict[str, pd.Series] = {}
    for idx, ticker in enumerate(tickers):
        spec = specs.get(
            ticker,
            {"start": 100.0, "end": 108.0, "wave1": 3.0, "wave2": 1.5, "freq1": 2.0, "vol": 0.8, "round_digits": 2},
        )
        local_rng = np.random.default_rng(1000 + idx * 97)
        walk = np.cumsum(local_rng.normal(0.0, spec["vol"], n))
        if n > 1:
            walk -= np.linspace(walk[0], walk[-1], n)
        else:
            walk = np.array([0.0])
        base_curve = (
            spec["start"]
            + (spec["end"] - spec["start"]) * t
            + spec["wave1"] * np.sin(t * spec["freq1"] * np.pi)
            + spec["wave2"] * np.cos(t * 4.1 * np.pi)
            + walk
        )
        digits = int(spec["round_digits"])
        series = pd.Series(np.round(base_curve, digits), index=dates, name=ticker)
        price_dict[ticker] = series.clip(lower=1.0)

    return pd.DataFrame(price_dict, index=dates), usdjpy


def _extract_series_col(raw: pd.DataFrame, sym: str, col_name: str) -> pd.Series | None:
    if raw is None or raw.empty:
        return None
    if isinstance(raw.columns, pd.MultiIndex):
        lvl0 = raw.columns.get_level_values(0)
        lvl1 = raw.columns.get_level_values(1)
        if sym in lvl0 and col_name in raw[sym]:
            s = raw[sym][col_name]
        elif col_name in lvl0 and sym in lvl1:
            s = raw[col_name][sym]
        else:
            return None
    elif col_name in raw.columns:
        s = raw[col_name]
    else:
        return None

    if isinstance(s, pd.DataFrame):
        s = s.iloc[:, 0]
    s = pd.to_numeric(s, errors="coerce").dropna()
    if s.empty:
        return None
    s.index = pd.to_datetime(s.index).tz_localize(None).normalize()
    s = s[~s.index.duplicated(keep="last")].sort_index()
    return s


def _extract_close_series(raw: pd.DataFrame, sym: str) -> pd.Series | None:
    return _extract_series_col(raw, sym, "Close")


def unadjust_close_for_splits(
    close_series: pd.Series | None,
    splits_series: pd.Series | None,
) -> pd.Series | None:
    """
    Yahoo Finance returns split-adjusted historical Close prices even when auto_adjust=False.
    Multiply closes strictly prior to each split date (ratio > 0 and != 1) by that ratio so
    pre-split unadjusted close aligns cleanly with ledger SPLIT events.
    """
    if close_series is None or close_series.empty or splits_series is None or splits_series.empty:
        return close_series

    out = close_series.copy().astype(float)
    out_idx = pd.to_datetime(out.index)
    if out_idx.tz is not None:
        out_idx = out_idx.tz_localize(None)
    out.index = out_idx.normalize()

    valid_splits = splits_series[splits_series.notna() & (splits_series > 0) & (splits_series != 1.0)]
    if valid_splits.empty:
        return out

    for split_dt, ratio in valid_splits.items():
        split_ts = pd.Timestamp(split_dt)
        if split_ts.tzinfo is not None:
            split_ts = split_ts.tz_localize(None)
        split_ts = split_ts.normalize()
        mask = out.index < split_ts
        if mask.any():
            out.loc[mask] = out.loc[mask] * float(ratio)
    return out


def resolve_market_series_from_cache(
    sym: str,
    dates: pd.DatetimeIndex,
    full_idx: pd.DatetimeIndex,
    live_series: pd.Series | None,
    cached_entry: dict[str, Any] | None,
    provisional_price: float | None = None,
    stale_ref_date: pd.Timestamp | None = None,
) -> tuple[pd.Series, dict[str, Any] | None, str | None, str | None]:
    """
    Merge newly fetched daily closes with date-keyed cached daily closes so a
    tail outage never overwrites past equity curves. Returns:
      (aligned_series, updated_cache_entry, observed_as_of, status_flag)
    status_flag is None (fresh), 'stale' (filled from cache), or 'unpriced' (provisional).
    """
    hist_map: dict[str, float] = {}
    if cached_entry and isinstance(cached_entry.get("history"), dict):
        for k, v in cached_entry["history"].items():
            try:
                hist_map[str(k)] = float(v)
            except (TypeError, ValueError):
                continue

    latest_observed_str: str | None = cached_entry.get("asOf") if cached_entry else None
    used_stale = False

    if live_series is not None and not live_series.empty:
        for ts, val in live_series.items():
            hist_map[ts.strftime("%Y-%m-%d")] = round(float(val), 4)
        latest_observed_str = live_series.index[-1].strftime("%Y-%m-%d")
        # Detect if latest live observation lags behind the reference date by > 7 calendar days (~5 business days, tolerating New Year's / Golden Week)
        ref_dt = stale_ref_date if stale_ref_date is not None else dates[-1]
        if (ref_dt - live_series.index[-1]).days > 7:
            used_stale = True
    elif hist_map:
        used_stale = True
    elif cached_entry and cached_entry.get("price") is not None:
        hist_map[dates[-1].strftime("%Y-%m-%d")] = float(cached_entry["price"])
        used_stale = True

    if hist_map:
        merged = pd.Series(
            {pd.Timestamp(k): v for k, v in hist_map.items()}
        ).sort_index()
        s_filled = merged.reindex(full_idx).ffill().bfill()
        aligned = s_filled.reindex(dates)
        if aligned.notna().all():
            sorted_hist = dict(sorted(hist_map.items())[-730:])
            last_key = list(sorted_hist.keys())[-1]
            updated_entry = {
                "price": sorted_hist[last_key],
                "asOf": latest_observed_str or last_key,
                "history": sorted_hist,
            }
            return aligned, updated_entry, updated_entry["asOf"], ("stale" if used_stale else None)

    if provisional_price is not None and provisional_price > 0:
        aligned = pd.Series(float(provisional_price), index=dates, dtype=float)
        return aligned, cached_entry, None, "unpriced"

    raise RuntimeError(f"銘柄 {sym} の価格を取得できず、キャッシュも存在しません。")


def detect_unrecorded_split_jumps(
    sym: str,
    aligned: pd.Series,
    recorded_split_dates: set[str] | None = None,
) -> str | None:
    """Detect suspicious single-day price jumps (>65% up or >=40% drop) lacking a SPLIT event."""
    if aligned is None or len(aligned) < 2:
        return None
    splits = recorded_split_dates or set()
    prev_val: float | None = None
    for ts, val in aligned.items():
        cur = float(val)
        dt_str = ts.strftime("%Y-%m-%d")
        if prev_val is not None and prev_val > 0 and cur > 0 and dt_str not in splits:
            ratio = cur / prev_val
            if ratio <= 0.60 or ratio >= 1.65:
                return (
                    f"銘柄 {sym} に急激な価格変動（{dt_str}）を検出しました。"
                    "株式分割・併合（SPLIT）の記録漏れがないか確認してください。"
                )
        prev_val = cur
    return None


def fetch_live_market_data(
    tickers: list[str],
    start_date: str,
    end_date: str,
    provisional_prices: dict[str, float] | None = None,
    cache_path: Path = PRICE_CACHE_PATH,
    split_dates_by_ticker: dict[str, set[str]] | None = None,
) -> tuple[pd.DataFrame, pd.Series, list[str], dict[str, str]]:
    """
    Fetch historical daily close prices from Yahoo Finance via yfinance.
    Uses date-keyed price_cache.json to preserve past daily curves and falls back
    provisionally to execution price for brand-new unpriced/mistyped tickers.
    """
    import yfinance as yf

    dates = _resolve_date_index(start_date, end_date)
    all_symbols = list(dict.fromkeys(tickers + ["USDJPY=X"]))
    anchor_start = min(pd.Timestamp(start_date), pd.Timestamp(end_date))
    anchor_end = max(pd.Timestamp(end_date), dates[-1])
    fetch_start = (anchor_start - pd.Timedelta(days=14)).strftime("%Y-%m-%d")
    fetch_end = (pd.Timestamp(end_date) + pd.Timedelta(days=2)).strftime("%Y-%m-%d")
    full_idx = pd.date_range(start=fetch_start, end=anchor_end, freq="D")
    stale_ref_date = min(dates[-1], pd.Timestamp(end_date))

    price_cache = load_json(cache_path, {"symbols": {}})
    cached_symbols: dict[str, Any] = dict(price_cache.get("symbols", {}))
    warnings: list[str] = []

    raw = pd.DataFrame()
    try:
        raw = yf.download(
            tickers=all_symbols,
            start=fetch_start,
            end=fetch_end,
            interval="1d",
            auto_adjust=False,
            actions=True,
            progress=False,
            group_by="ticker",
            threads=False,
        )
    except Exception as exc:
        warnings.append(f"株価の一括取得で一時エラーが発生したため、個別再取得または保存済みデータを使用しました ({exc})")

    closes = pd.DataFrame(index=dates)
    stale_symbols: list[str] = []
    unpriced_symbols: list[str] = []
    as_of_map: dict[str, str] = {}

    for sym in all_symbols:
        live_series = _extract_close_series(raw, sym)
        splits_series = _extract_series_col(raw, sym, "Stock Splits") if sym != "USDJPY=X" else None
        if live_series is None or live_series.empty:
            try:
                hist = yf.Ticker(sym).history(
                    start=fetch_start,
                    end=fetch_end,
                    auto_adjust=False,
                    actions=True,
                )
                live_series = _extract_close_series(hist, sym)
                if sym != "USDJPY=X":
                    splits_series = _extract_series_col(hist, sym, "Stock Splits")
            except Exception:
                live_series = None

        if sym != "USDJPY=X" and live_series is not None and not live_series.empty:
            live_series = unadjust_close_for_splits(live_series, splits_series)

        cached_entry = cached_symbols.get(sym)
        live_series_for_merge = live_series
        if (
            sym != "USDJPY=X"
            and live_series is not None
            and not live_series.empty
            and cached_entry
            and isinstance(cached_entry.get("history"), dict)
        ):
            cached_hist = cached_entry["history"]
            mismatch_dt = None
            for ts, val in live_series.items():
                k = ts.strftime("%Y-%m-%d")
                if k in cached_hist:
                    try:
                        old_v = float(cached_hist[k])
                    except (TypeError, ValueError):
                        continue
                    cur_v = float(val)
                    if old_v > 0 and cur_v > 0:
                        r = cur_v / old_v
                        if r <= 0.70 or r >= 1.30:
                            mismatch_dt = k
                            break
            if mismatch_dt:
                warnings.append(
                    f"銘柄 {sym} の取得価格が保存済みキャッシュと大きく乖離しています（{mismatch_dt}）。"
                    "過去履歴保護のためキャッシュ上書きを停止し、前回保存価格を維持しています。"
                )
                live_series_for_merge = None

        prov = None if sym == "USDJPY=X" else (provisional_prices or {}).get(sym)
        aligned, updated_entry, observed_as_of, status_flag = resolve_market_series_from_cache(
            sym=sym,
            dates=dates,
            full_idx=full_idx,
            live_series=live_series_for_merge,
            cached_entry=cached_entry,
            provisional_price=prov,
            stale_ref_date=stale_ref_date,
        )
        closes[sym] = aligned
        if sym != "USDJPY=X":
            jump_warn = detect_unrecorded_split_jumps(
                sym,
                aligned,
                (split_dates_by_ticker or {}).get(sym),
            )
            if jump_warn:
                warnings.append(jump_warn)
        if updated_entry is not None:
            cached_symbols[sym] = updated_entry
        if observed_as_of:
            as_of_map[sym] = observed_as_of
        if status_flag == "stale":
            stale_symbols.append(sym)
        elif status_flag == "unpriced":
            unpriced_symbols.append(sym)

    if stale_symbols:
        warnings.append(
            f"一部銘柄（{', '.join(stale_symbols)}）の最新価格が取得できなかったため、過去の保存価格で補完しています。"
        )
    if unpriced_symbols:
        warnings.append(
            f"銘柄（{', '.join(unpriced_symbols)}）の市場価格が見つからないため、約定単価で暫定計算しています。コードをご確認ください。"
        )

    atomic_write_json(
        cache_path,
        {
            "updatedAt": datetime.now(JST).isoformat(timespec="seconds"),
            "symbols": cached_symbols,
        },
    )

    usdjpy = closes["USDJPY=X"].copy()
    prices = closes[tickers].copy() if tickers else pd.DataFrame(index=dates)
    return prices, usdjpy, warnings, as_of_map


def _assert_no_nonfinite(obj: Any, path: str = "root") -> None:
    if isinstance(obj, float):
        if not math.isfinite(obj):
            raise ValueError(f"Non-finite float detected at {path}: {obj}")
    elif isinstance(obj, dict):
        for k, v in obj.items():
            _assert_no_nonfinite(v, f"{path}.{k}")
    elif isinstance(obj, list):
        for idx, v in enumerate(obj):
            _assert_no_nonfinite(v, f"{path}[{idx}]")


def _build_daily_headline(
    history: list[dict[str, Any]],
    active_trades_count: int,
    leader_id: str,
    trailer_id: str,
    is_tie: bool,
    lead_amount: int,
    players_meta_by_id: dict[str, dict[str, Any]],
    is_finished: bool = False,
    is_pre_season: bool = False,
) -> tuple[str, int]:
    """Generate a 100% factual, zero-API daily micro-commentary headline."""
    if is_finished:
        if is_tie:
            return "シーズン決着！最終日まで同点の歴史的引き分け！", 0
        leader_name = players_meta_by_id[leader_id]["name"]
        return f"シーズン決着！{leader_name} が ¥{lead_amount:,} 差で優勝！", 0

    if is_pre_season:
        return "ふたりの10万円バトル、まもなく開幕！", 0

    if active_trades_count == 0:
        return "ふたりの10万円バトル、開幕！最初の取引スクショをLINEで送ろう", 0

    if len(history) < 2:
        if is_tie:
            return "初日からぴったり同点！緊張のスタート", 0
        leader_name = players_meta_by_id[leader_id]["name"]
        return f"{leader_name} が ¥{lead_amount:,} リードでスタート！", 0

    prev_spread = int(history[-2]["spreadJpy"])
    curr_spread = int(history[-1]["spreadJpy"])
    spread_change = curr_spread - prev_spread  # >0 means Sogo gained relative to Rico

    if is_tie:
        return "前回から追いつき、現在ぴったり同点！", abs(spread_change)

    leader_name = players_meta_by_id[leader_id]["name"]
    trailer_name = players_meta_by_id[trailer_id]["name"]

    prev_leader = "sogo" if prev_spread > 0 else ("rico" if prev_spread < 0 else None)
    if prev_leader is not None and prev_leader != leader_id:
        return f"前回から大逆転！{leader_name} が首位を奪還！", abs(spread_change)

    prev_abs = abs(prev_spread)
    curr_abs = abs(curr_spread)
    delta_gap = curr_abs - prev_abs

    if delta_gap < 0:
        return f"{trailer_name} が前回から ¥{abs(delta_gap):,} 追い上げた！", abs(delta_gap)
    if delta_gap > 0:
        return f"{leader_name} がリードを ¥{delta_gap:,} 広げた！", delta_gap
    return f"{leader_name} が ¥{lead_amount:,} リードをキープ中", 0


def _normalize_time_key(val: str) -> str:
    raw = str(val or "").strip()
    if not raw:
        return "99:99"
    m = re.match(r"^(\d{1,2}):(\d{2})(?::(\d{2}))?$", raw)
    if m:
        hh = int(m.group(1))
        mm = int(m.group(2))
        ss = m.group(3)
        return f"{hh:02d}:{mm:02d}:{ss}" if ss else f"{hh:02d}:{mm:02d}"
    return raw


def check_ledger_integrity(trades_doc: dict[str, Any]) -> list[str]:
    """Strictly replay all ACTIVE trades to catch overdrafts, oversells, and unowned sells."""
    validated = validate_and_normalize_trades(trades_doc)
    battle = validated["battle"]
    initial_capital = float(battle["initialCapitalJpy"])
    player_ids = ["sogo", "rico"]
    cash_by_player = {pid: initial_capital for pid in player_ids}
    shares_by_player: dict[str, dict[str, float]] = {pid: {} for pid in player_ids}
    errors: list[str] = []

    active_trades = [tr for tr in validated["trades"] if tr.get("status", "ACTIVE") == "ACTIVE"]
    trades = sorted(
        active_trades,
        key=lambda tr: (tr["date"], int(tr.get("seq", 0)), _normalize_time_key(tr.get("executedAt") or ""), tr.get("id", "")),
    )

    for tr in trades:
        pid = tr["playerId"]
        ticker = tr["ticker"]
        side = tr["side"]
        currency = tr["currency"]
        shares = float(tr["shares"])
        price = float(tr["price"])
        fee_jpy = float(tr.get("feeJpy", 0.0))
        fx_trade = tr.get("fxRate")

        if side == "BUY":
            if tr.get("amountJpy") is not None:
                outflow = float(tr["amountJpy"])
            else:
                if currency == "USD" and fx_trade is None:
                    errors.append(f"{tr['id']} ({tr['name']}): 米国株の買付には fxRate または amountJpy が必要です。")
                    continue
                outflow = shares * price * (1.0 if currency == "JPY" else float(fx_trade)) + fee_jpy
            cash_by_player[pid] -= outflow
            if cash_by_player[pid] < -0.5:
                errors.append(
                    f"{tr['id']} ({tr['date']} {pid} {tr['name']}): 買付余力が不足しています（残高 {cash_by_player[pid]:.0f}円）。"
                )
            shares_by_player[pid][ticker] = shares_by_player[pid].get(ticker, 0.0) + shares

        elif side == "SELL":
            held = shares_by_player[pid].get(ticker, 0.0)
            if held <= 1e-8:
                errors.append(f"{tr['id']} ({tr['date']} {pid} {tr['name']}): 未保有銘柄の売却です。")
                continue
            if shares > held + 1e-6:
                errors.append(
                    f"{tr['id']} ({tr['date']} {pid} {tr['name']}): 売却株数({shares})が保有株数({held:.4g})を超過しています。"
                )
                continue
            if tr.get("amountJpy") is not None:
                inflow = float(tr["amountJpy"])
            else:
                if currency == "USD" and fx_trade is None:
                    errors.append(f"{tr['id']} ({tr['name']}): 米国株の売却には fxRate または amountJpy が必要です。")
                    continue
                inflow = shares * price * (1.0 if currency == "JPY" else float(fx_trade)) - fee_jpy
            cash_by_player[pid] += inflow
            rem = held - shares
            shares_by_player[pid][ticker] = 0.0 if rem <= 1e-8 else rem

        elif side == "DIVIDEND":
            if tr.get("amountJpy") is not None:
                div_jpy = float(tr["amountJpy"])
            else:
                if currency == "USD" and fx_trade is None:
                    errors.append(f"{tr['id']} ({tr['name']}): 米国株の配当には fxRate または amountJpy が必要です。")
                    continue
                div_jpy = shares * price * (1.0 if currency == "JPY" else float(fx_trade)) - fee_jpy
            cash_by_player[pid] += div_jpy

        elif side == "SPLIT":
            held = shares_by_player[pid].get(ticker, 0.0)
            if held <= 1e-8:
                errors.append(f"{tr['id']} ({tr['date']} {pid} {tr['name']}): 保有していない銘柄への株式分割（SPLIT）です。")
                continue
            shares_by_player[pid][ticker] = held * float(tr.get("splitRatio", shares))

    return errors


def compute_dashboard(
    trades_doc: dict[str, Any],
    reports: list[dict[str, Any]],
    prices: pd.DataFrame,
    usdjpy: pd.Series,
    is_demo: bool,
    warnings: list[str] | None = None,
    as_of_map: dict[str, str] | None = None,
    eval_date: str | None = None,
) -> dict[str, Any]:
    validated = validate_and_normalize_trades(trades_doc)
    battle = validated["battle"]
    initial_capital = float(battle["initialCapitalJpy"])
    players_meta = battle["players"]
    players_meta_by_id = {p["id"]: p for p in players_meta}
    player_ids = ["sogo", "rico"]
    all_warnings = list(warnings or [])

    raw_dates = list(prices.index)
    raw_latest_dt_str = raw_dates[-1].strftime("%Y-%m-%d")
    end_date_cfg = battle.get("endDate") or None
    if end_date_cfg:
        clamped = [d for d in raw_dates if d.strftime("%Y-%m-%d") <= end_date_cfg]
        dates = clamped if clamped else [raw_dates[0]]
    else:
        dates = raw_dates

    latest_dt = dates[-1]
    latest_dt_str = latest_dt.strftime("%Y-%m-%d")
    check_dt_str = eval_date or raw_latest_dt_str
    is_pre_season = bool(check_dt_str < battle["startDate"])
    if is_demo:
        is_finished = bool(end_date_cfg and check_dt_str >= end_date_cfg)
    else:
        # In live mode, finalize only after end_date has fully elapsed (so final day trading + US close finish first)
        is_finished = bool(end_date_cfg and check_dt_str > end_date_cfg)
    effective_cutoff_str = min(check_dt_str, end_date_cfg) if end_date_cfg else check_dt_str

    all_trades = validated["trades"]
    active_trades = [
        tr for tr in all_trades
        if tr.get("status", "ACTIVE") == "ACTIVE" and tr["date"] <= effective_cutoff_str
    ]
    future_trades = [
        tr for tr in all_trades
        if tr.get("status", "ACTIVE") == "ACTIVE" and tr["date"] > effective_cutoff_str
    ]
    if future_trades:
        all_warnings.append(f"未来の日付（{future_trades[0]['date']}など）の取引は集計対象外です。")

    trades = sorted(
        active_trades,
        key=lambda tr: (tr["date"], int(tr.get("seq", 0)), _normalize_time_key(tr.get("executedAt") or ""), tr.get("id", "")),
    )

    ledgers: dict[str, dict[str, Any]] = {}
    for pid in player_ids:
        ledgers[pid] = {
            "cashJpy": initial_capital,
            "realizedPnlJpy": 0.0,
            "dividendsJpy": 0.0,
            "positions": {},
        }

    history: list[dict[str, Any]] = []
    trade_idx = 0
    num_trades = len(trades)
    mid_battle_overdraft: set[str] = set()
    prev_dt = dates[-2] if len(dates) >= 2 else None
    prev_dt_str = prev_dt.strftime("%Y-%m-%d") if prev_dt is not None else None
    prev_mv_jpy_by_player: dict[str, dict[str, float]] = {pid: {} for pid in player_ids}
    today_net_flow_jpy: dict[str, dict[str, float]] = {pid: {} for pid in player_ids}

    week_target_dt = latest_dt - pd.Timedelta(days=7)
    week_candidates = [d for d in dates if d <= week_target_dt]
    week_ago_dt = week_candidates[-1] if week_candidates else None
    week_ago_dt_str = week_ago_dt.strftime("%Y-%m-%d") if week_ago_dt is not None else None
    week_mv_jpy_by_player: dict[str, dict[str, float]] = {pid: {} for pid in player_ids}
    week_net_flow_jpy: dict[str, dict[str, float]] = {pid: {} for pid in player_ids}
    settled_jpy_by_id: dict[str, int] = {}

    for day_idx, dt in enumerate(dates):
        dt_str = dt.strftime("%Y-%m-%d")
        is_last_day = day_idx == len(dates) - 1
        fx_today = float(usdjpy.loc[dt])
        day_events: list[dict[str, Any]] = []

        while trade_idx < num_trades and (trades[trade_idx]["date"] <= dt_str or is_last_day):
            tr = trades[trade_idx]
            trade_idx += 1

            pid = tr["playerId"]
            ledger = ledgers[pid]
            positions = ledger["positions"]
            ticker = tr["ticker"]
            side = tr["side"]
            currency = tr["currency"]
            shares = float(tr["shares"])
            price = float(tr["price"])
            fx_trade = float(tr.get("fxRate", 1.0 if currency == "JPY" else fx_today))
            fee_jpy = float(tr.get("feeJpy", 0.0))

            if side == "BUY":
                cost_native = shares * price
                if tr.get("amountJpy") is not None:
                    total_outflow = float(tr["amountJpy"])
                    cost_jpy_ex_fee = max(0.0, total_outflow - fee_jpy)
                else:
                    cost_jpy_ex_fee = cost_native * (1.0 if currency == "JPY" else fx_trade)
                    total_outflow = cost_jpy_ex_fee + fee_jpy
                settled_jpy_by_id[tr["id"]] = round(total_outflow)
                ledger["cashJpy"] -= total_outflow
                if is_last_day:
                    today_net_flow_jpy[pid][ticker] = today_net_flow_jpy[pid].get(ticker, 0.0) + total_outflow
                if week_ago_dt_str is None or dt_str > week_ago_dt_str:
                    week_net_flow_jpy[pid][ticker] = week_net_flow_jpy[pid].get(ticker, 0.0) + total_outflow
                if ledger["cashJpy"] < -0.5:
                    mid_battle_overdraft.add(pid)

                pos = positions.get(ticker)
                if pos is None or pos["shares"] <= 1e-8:
                    # Fresh position or clean re-buy after full exit
                    prev_realized = pos["realizedPnlJpy"] if pos else 0.0
                    prev_divs = pos["dividendsJpy"] if pos else 0.0
                    positions[ticker] = {
                        "ticker": ticker,
                        "name": tr["name"],
                        "assetType": tr["assetType"],
                        "currency": currency,
                        "shares": 0.0,
                        "costNative": 0.0,
                        "costJpy": 0.0,
                        "costJpyExFee": 0.0,
                        "realizedPnlJpy": prev_realized,
                        "dividendsJpy": prev_divs,
                        "firstBuyDate": tr["date"],
                        "lastTradeDate": tr["date"],
                        "thesis": tr.get("thesis", ""),
                    }
                    pos = positions[ticker]

                pos["shares"] += shares
                pos["costNative"] += cost_native
                pos["costJpy"] += total_outflow
                pos["costJpyExFee"] += cost_jpy_ex_fee
                pos["lastTradeDate"] = tr["date"]
                if tr.get("thesis"):
                    pos["thesis"] = tr["thesis"]

            elif side == "SELL":
                if ticker in positions and positions[ticker]["shares"] > 1e-8:
                    pos = positions[ticker]
                    if shares > pos["shares"] + 1e-6:
                        all_warnings.append(
                            f"{players_meta_by_id[pid]['name']} の {tr['name']} 売却株数({shares})が保有数({pos['shares']:.4g})を超過したため、保有分のみ売却として計算しました。"
                        )
                    sell_shares = min(shares, pos["shares"])
                    ratio = sell_shares / pos["shares"]
                    removed_cost_native = pos["costNative"] * ratio
                    removed_cost_jpy = pos["costJpy"] * ratio
                    removed_cost_ex_fee = pos["costJpyExFee"] * ratio

                    if tr.get("amountJpy") is not None:
                        net_inflow = float(tr["amountJpy"]) * (sell_shares / shares)
                    else:
                        proceeds_native = sell_shares * price
                        proceeds_jpy = proceeds_native * (1.0 if currency == "JPY" else fx_trade)
                        net_inflow = proceeds_jpy - fee_jpy
                    settled_jpy_by_id[tr["id"]] = round(net_inflow)
                    realized = net_inflow - removed_cost_jpy
                    if is_last_day:
                        today_net_flow_jpy[pid][ticker] = today_net_flow_jpy[pid].get(ticker, 0.0) - net_inflow
                    if week_ago_dt_str is None or dt_str > week_ago_dt_str:
                        week_net_flow_jpy[pid][ticker] = week_net_flow_jpy[pid].get(ticker, 0.0) - net_inflow

                    ledger["cashJpy"] += net_inflow
                    ledger["realizedPnlJpy"] += realized
                    pos["realizedPnlJpy"] += realized
                    pos["shares"] -= sell_shares
                    pos["costNative"] -= removed_cost_native
                    pos["costJpy"] -= removed_cost_jpy
                    pos["costJpyExFee"] -= removed_cost_ex_fee
                    pos["lastTradeDate"] = tr["date"]

                    if pos["shares"] <= 1e-8:
                        pos["shares"] = 0.0
                        pos["costNative"] = 0.0
                        pos["costJpy"] = 0.0
                        pos["costJpyExFee"] = 0.0
                else:
                    settled_jpy_by_id[tr["id"]] = 0
                    all_warnings.append(
                        f"{players_meta_by_id[pid]['name']} の未保有銘柄（{tr['name']}）に対する売却記録は残高計算から除外しました。"
                    )

            elif side == "DIVIDEND":
                if tr.get("amountJpy") is not None:
                    div_jpy = float(tr["amountJpy"])
                else:
                    div_jpy = shares * price * (1.0 if currency == "JPY" else fx_trade) - fee_jpy
                settled_jpy_by_id[tr["id"]] = round(div_jpy)
                ledger["cashJpy"] += div_jpy
                ledger["dividendsJpy"] += div_jpy
                if ticker in positions:
                    positions[ticker]["dividendsJpy"] += div_jpy

            elif side == "SPLIT":
                settled_jpy_by_id[tr["id"]] = 0
                split_ratio = float(tr.get("splitRatio", shares))
                if ticker in positions and positions[ticker]["shares"] > 1e-8:
                    positions[ticker]["shares"] *= split_ratio
                    positions[ticker]["lastTradeDate"] = tr["date"]

            day_events.append(
                {
                    "id": tr.get("id"),
                    "playerId": pid,
                    "side": side,
                    "ticker": ticker,
                    "name": tr["name"],
                    "date": tr["date"],
                    "settledOn": dt_str,
                }
            )

        equities_rounded: dict[str, int] = {}
        returns_pct: dict[str, float] = {}
        for pid in player_ids:
            ledger = ledgers[pid]
            stock_val_jpy = 0.0
            for ticker, pos in ledger["positions"].items():
                if pos["shares"] <= 1e-8:
                    continue
                mkt_price = float(prices.loc[dt, ticker])
                fx_mul = 1.0 if pos["currency"] == "JPY" else fx_today
                pos_val_jpy = pos["shares"] * mkt_price * fx_mul
                stock_val_jpy += pos_val_jpy
                if prev_dt_str is not None and dt_str == prev_dt_str:
                    prev_mv_jpy_by_player[pid][ticker] = pos_val_jpy
                if week_ago_dt_str is not None and dt_str == week_ago_dt_str:
                    week_mv_jpy_by_player[pid][ticker] = pos_val_jpy
            total_eq = ledger["cashJpy"] + stock_val_jpy
            rounded_eq = round(total_eq)
            equities_rounded[pid] = rounded_eq
            returns_pct[pid] = round(((rounded_eq - initial_capital) / initial_capital) * 100.0, 2)

        # Compute spread strictly from the exact rounded integer equities (zero 1-yen discrepancy!)
        spread_jpy = equities_rounded["sogo"] - equities_rounded["rico"]
        history.append(
            {
                "date": dt_str,
                "sogoEquity": equities_rounded["sogo"],
                "ricoEquity": equities_rounded["rico"],
                "sogoReturnPct": returns_pct["sogo"],
                "ricoReturnPct": returns_pct["rico"],
                "spreadJpy": spread_jpy,
                "usdjpy": round(fx_today, 2),
                "events": day_events,
            }
        )

    for pid in sorted(mid_battle_overdraft):
        pname = players_meta_by_id[pid]["name"]
        all_warnings.append(f"{pname} の取引履歴の途中で買付余力が0円未満（資金超過）になる取引が含まれています。")

    prev_dt = dates[-2] if len(dates) >= 2 else dates[-1]
    latest_fx = float(usdjpy.loc[latest_dt])
    prev_fx = float(usdjpy.loc[prev_dt])
    fx_change = round(latest_fx - prev_fx, 2)
    fx_change_pct = round((fx_change / prev_fx) * 100.0, 2) if prev_fx else 0.0

    lead_changes = 0
    prev_leader: str | None = None
    for pt in history:
        if pt["spreadJpy"] > 0:
            cur_leader = "sogo"
        elif pt["spreadJpy"] < 0:
            cur_leader = "rico"
        else:
            continue
        if prev_leader is not None and cur_leader != prev_leader:
            lead_changes += 1
        prev_leader = cur_leader

    players_out: dict[str, Any] = {}
    for pid in player_ids:
        meta = players_meta_by_id[pid]
        ledger = ledgers[pid]
        holdings_out: list[dict[str, Any]] = []
        stock_val_total = 0.0
        unrealized_total = 0.0
        allocation = {"JP_STOCK": 0.0, "US_STOCK": 0.0, "ETF": 0.0, "CASH": max(0.0, ledger["cashJpy"])}

        temp_holdings: list[dict[str, Any]] = []
        for ticker, pos in ledger["positions"].items():
            if pos["shares"] <= 1e-8:
                continue
            cur_price = float(prices.loc[latest_dt, ticker])
            is_usd = pos["currency"] == "USD"
            fx_mul = latest_fx if is_usd else 1.0

            mkt_val_jpy = pos["shares"] * cur_price * fx_mul
            prev_mv_jpy = prev_mv_jpy_by_player[pid].get(ticker, 0.0)
            net_flow_today = today_net_flow_jpy[pid].get(ticker, 0.0)
            day_pnl_jpy = mkt_val_jpy - prev_mv_jpy - net_flow_today

            week_mv_jpy = week_mv_jpy_by_player[pid].get(ticker, 0.0)
            net_flow_week = week_net_flow_jpy[pid].get(ticker, 0.0)
            week_pnl_jpy = mkt_val_jpy - week_mv_jpy - net_flow_week

            avg_cost_native = pos["costNative"] / pos["shares"]
            avg_cost_jpy = pos["costJpy"] / pos["shares"]
            unrealized_jpy = mkt_val_jpy - pos["costJpy"]
            unrealized_pct = (unrealized_jpy / pos["costJpy"]) * 100.0 if pos["costJpy"] else 0.0

            if is_usd and pos["costNative"] > 0:
                avg_acq_fx = pos["costJpyExFee"] / pos["costNative"]
                fx_pnl_jpy = (latest_fx - avg_acq_fx) * pos["shares"] * cur_price
            else:
                fx_pnl_jpy = 0.0

            stock_val_total += mkt_val_jpy
            unrealized_total += unrealized_jpy
            atype = pos["assetType"]
            allocation[atype] = allocation.get(atype, 0.0) + mkt_val_jpy

            temp_holdings.append(
                {
                    "ticker": ticker,
                    "name": pos["name"],
                    "assetType": atype,
                    "currency": pos["currency"],
                    "shares": round(pos["shares"], 4),
                    "avgCostNative": round(avg_cost_native, 2),
                    "avgCostJpy": round(avg_cost_jpy, 1),
                    "currentPriceNative": round(cur_price, 2),
                    "marketValueJpy": round(mkt_val_jpy),
                    "costBasisJpy": round(pos["costJpy"]),
                    "unrealizedPnlJpy": round(unrealized_jpy),
                    "unrealizedPnlPct": round(unrealized_pct, 2),
                    "dayChangeJpy": round(day_pnl_jpy),
                    "weekChangeJpy": round(week_pnl_jpy),
                    "fxPnlJpy": round(fx_pnl_jpy),
                    "realizedPnlJpy": round(pos["realizedPnlJpy"]),
                    "dividendsJpy": round(pos["dividendsJpy"]),
                    "firstBuyDate": pos["firstBuyDate"],
                    "lastTradeDate": pos["lastTradeDate"],
                    "thesis": pos["thesis"],
                }
            )

        total_equity = round(ledger["cashJpy"] + stock_val_total)
        for h in temp_holdings:
            h["weightPct"] = round((h["marketValueJpy"] / total_equity) * 100.0, 1) if total_equity > 0 else 0.0
            holdings_out.append(h)

        holdings_out.sort(key=lambda x: x["marketValueJpy"], reverse=True)

        eq_key = f"{pid}Equity"
        latest_eq = history[-1][eq_key] if history else total_equity
        prev_eq = history[-2][eq_key] if len(history) >= 2 else round(initial_capital)
        day_change_jpy = latest_eq - prev_eq
        day_change_pct = round((day_change_jpy / prev_eq) * 100.0, 2) if prev_eq else 0.0

        total_pnl_jpy = round(latest_eq - initial_capital)
        total_return_pct = round(((latest_eq - initial_capital) / initial_capital) * 100.0, 2)
        cash_jpy = round(ledger["cashJpy"])
        cash_ratio_pct = round((max(0.0, ledger["cashJpy"]) / latest_eq) * 100.0, 1) if latest_eq > 0 else 100.0

        alloc_pct = {
            k: round((v / latest_eq) * 100.0, 1) if latest_eq > 0 else 0.0
            for k, v in allocation.items()
        }

        players_out[pid] = {
            "id": pid,
            "name": meta["name"],
            "color": meta["color"],
            "style": meta.get("style", ""),
            "totalEquityJpy": latest_eq,
            "cashJpy": cash_jpy,
            "stockValueJpy": round(stock_val_total),
            "cashRatioPct": cash_ratio_pct,
            "totalPnlJpy": total_pnl_jpy,
            "totalReturnPct": total_return_pct,
            "dayChangeJpy": day_change_jpy,
            "dayChangePct": day_change_pct,
            "unrealizedPnlJpy": round(unrealized_total),
            "realizedPnlJpy": round(ledger["realizedPnlJpy"]),
            "dividendsJpy": round(ledger["dividendsJpy"]),
            "allocationJpy": {k: round(v) for k, v in allocation.items()},
            "allocationPct": alloc_pct,
            "holdings": holdings_out,
        }

    sogo_eq = players_out["sogo"]["totalEquityJpy"]
    rico_eq = players_out["rico"]["totalEquityJpy"]
    diff = sogo_eq - rico_eq
    is_tie = diff == 0
    leader_id = "sogo" if diff >= 0 else "rico"
    trailer_id = "rico" if diff >= 0 else "sogo"
    lead_amount = abs(diff)
    to_overtake_jpy = 0 if is_tie else lead_amount + 1
    lead_return_pct = round(
        abs(players_out["sogo"]["totalReturnPct"] - players_out["rico"]["totalReturnPct"]),
        2,
    )

    daily_headline, spread_change_jpy = _build_daily_headline(
        history=history,
        active_trades_count=len(trades),
        leader_id=leader_id,
        trailer_id=trailer_id,
        is_tie=is_tie,
        lead_amount=lead_amount,
        players_meta_by_id=players_meta_by_id,
        is_finished=is_finished,
        is_pre_season=is_pre_season,
    )

    daily_mover: dict[str, Any] | None = None
    best_abs_move = 0
    for pid in player_ids:
        for h in players_out[pid]["holdings"]:
            dc = int(h.get("dayChangeJpy", 0))
            if abs(dc) > best_abs_move:
                best_abs_move = abs(dc)
                daily_mover = {
                    "playerId": pid,
                    "ticker": h["ticker"],
                    "name": h["name"],
                    "dayChangeJpy": dc,
                }

    start_ts = pd.Timestamp(battle["startDate"])
    # Season labels use calendar days, including market holidays and weekends.
    # Price as-of dates below still refer to the valuation data.
    calendar_dt = pd.Timestamp(effective_cutoff_str)
    if is_pre_season:
        days_until_start = max(0, int((start_ts - pd.Timestamp(check_dt_str)).days))
        days_elapsed = 0
    else:
        days_until_start = 0
        days_elapsed = max(1, int((calendar_dt - start_ts).days) + 1)

    days_remaining: int | None = None
    if end_date_cfg:
        if is_finished:
            days_remaining = 0
        elif is_pre_season:
            end_ts = pd.Timestamp(end_date_cfg)
            days_remaining = max(0, int((end_ts - start_ts).days) + 1)
        else:
            end_ts = pd.Timestamp(end_date_cfg)
            days_remaining = max(0, int((end_ts - calendar_dt).days))

    recent_trades = []
    for tr in reversed(trades):
        recent_trades.append({**tr, "totalJpy": settled_jpy_by_id.get(tr["id"], 0)})

    market_snapshot = {
        "usdjpy": round(latest_fx, 2),
        "tickers": {
            col: {
                "price": round(float(prices.loc[latest_dt, col]), 2),
                "prevPrice": round(float(prices.loc[prev_dt, col]), 2),
            }
            for col in prices.columns
        },
    }

    ledger_hash_src = json.dumps(all_trades, sort_keys=True, ensure_ascii=False).encode("utf-8")
    ledger_version = hashlib.sha256(ledger_hash_src).hexdigest()[:12]

    jp_as_of = [v for k, v in (as_of_map or {}).items() if k.endswith(".T") and v]
    us_as_of = [v for k, v in (as_of_map or {}).items() if k != "USDJPY=X" and not k.endswith(".T") and v]
    raw_fx_as_of = (as_of_map or {}).get("USDJPY=X")
    if is_pre_season:
        as_of_out = raw_fx_as_of if (raw_fx_as_of and raw_fx_as_of <= check_dt_str) else check_dt_str
    else:
        as_of_out = latest_dt_str
    fx_as_of = raw_fx_as_of or as_of_out

    result = {
        "meta": {
            "schemaVersion": SCHEMA_VERSION,
            "ledgerVersion": ledger_version,
            "title": battle["title"],
            "subtitle": battle.get("subtitle", "¥100,000 STOCK BATTLE"),
            "startDate": battle["startDate"],
            "endDate": end_date_cfg,
            "seasonRules": battle.get("seasonRules", ""),
            "asOfDate": as_of_out,
            "updatedAt": datetime.now(JST).isoformat(timespec="seconds"),
            "initialCapitalJpy": int(initial_capital),
            "mode": "demo" if is_demo else "live",
            "usdjpy": round(latest_fx, 2),
            "usdjpyChange": fx_change,
            "usdjpyChangePct": fx_change_pct,
            "daysElapsed": days_elapsed,
            "daysRemaining": days_remaining,
            "daysUntilStart": days_until_start,
            "isPreSeason": is_pre_season,
            "isFinished": is_finished,
            "activeTradesCount": len(trades),
            "priceSources": {
                "jpStockAsOf": max(jp_as_of) if jp_as_of else None,
                "usStockAsOf": max(us_as_of) if us_as_of else None,
                "fxAsOf": fx_as_of,
            },
            "warnings": list(dict.fromkeys(all_warnings)),
        },
        "scoreboard": {
            "leaderId": leader_id,
            "trailerId": trailer_id,
            "isTie": is_tie,
            "leadAmountJpy": lead_amount,
            "toOvertakeJpy": to_overtake_jpy,
            "leadReturnPct": lead_return_pct,
            "leadChangesCount": lead_changes,
            "spreadChangeJpy": spread_change_jpy,
            "dailyHeadline": daily_headline,
            "dailyMover": daily_mover,
        },
        "players": players_out,
        "history": history,
        "recentTrades": recent_trades,
        "reports": reports,
        "marketSnapshot": market_snapshot,
    }
    _assert_no_nonfinite(result)
    return result


def sync_reports_only(output_path: Path = OUTPUT_PATH, reports_path: Path = REPORTS_PATH) -> None:
    if not output_path.exists():
        raise FileNotFoundError(f"{output_path} does not exist yet; run full update first.")
    dash = load_json(output_path, {})
    reports = load_json(reports_path, [])
    if TRADES_PATH.exists():
        try:
            validated = validate_and_normalize_trades(load_json(TRADES_PATH, {}))
            cur_hash = hashlib.sha256(
                json.dumps(validated["trades"], sort_keys=True, ensure_ascii=False).encode("utf-8")
            ).hexdigest()[:12]
            dash_hash = dash.get("meta", {}).get("ledgerVersion")
            if dash_hash and dash_hash != cur_hash:
                print(
                    f"[warn] dashboard.json ledgerVersion ({dash_hash}) differs from trades.json ({cur_hash}); run full update_prices.py to refresh valuations.",
                    file=sys.stderr,
                )
        except Exception as exc:
            print(f"[warn] Could not verify trades.json ledgerVersion during report sync: {exc}", file=sys.stderr)
    dash["reports"] = reports
    if "meta" in dash and isinstance(dash["meta"], dict):
        dash["meta"]["updatedAt"] = datetime.now(JST).isoformat(timespec="seconds")
    _assert_no_nonfinite(dash)
    atomic_write_json(output_path, dash)
    print(f"Synced {len(reports)} reports into {output_path}")


def main() -> None:
    parser = argparse.ArgumentParser(description="Update Stock Battle dashboard JSON.")
    parser.add_argument(
        "--demo",
        action="store_true",
        help="Use deterministic offline market prices instead of calling yfinance.",
    )
    parser.add_argument(
        "--sync-reports-only",
        action="store_true",
        help="Sync data/reports.json into existing data/dashboard.json without market fetching.",
    )
    parser.add_argument(
        "--check-ledger",
        action="store_true",
        help="Strictly validate data/trades.json for overdrafts, oversells, and schema issues.",
    )
    parser.add_argument(
        "--end-date",
        default=None,
        help="Override end date (YYYY-MM-DD). Defaults to 2026-12-21 in --demo mode, or today JST in live mode.",
    )
    args = parser.parse_args()

    if args.sync_reports_only:
        sync_reports_only()
        return

    raw_trades_doc = load_json(TRADES_PATH, {})
    if args.check_ledger:
        try:
            errors = check_ledger_integrity(raw_trades_doc)
        except Exception as exc:
            print(f"[error] Validation failed: {exc}", file=sys.stderr)
            raise SystemExit(1) from exc
        if errors:
            for err in errors:
                print(f"[error] {err}", file=sys.stderr)
            raise SystemExit(1)
        print(f"Ledger integrity check OK ({len(raw_trades_doc.get('trades', []))} records)")
        return

    validated = validate_and_normalize_trades(raw_trades_doc)
    reports = load_json(REPORTS_PATH, [])
    battle = validated["battle"]
    start_date = battle["startDate"]

    active_trades = [tr for tr in validated["trades"] if tr.get("status", "ACTIVE") == "ACTIVE"]
    tickers = list(dict.fromkeys(
        tr["ticker"] for tr in active_trades
        if tr.get("ticker") and tr.get("side") in {"BUY", "SELL"}
    ))
    split_dates_by_ticker: dict[str, set[str]] = {}
    for tr in active_trades:
        if tr.get("side") == "SPLIT" and tr.get("ticker"):
            split_dates_by_ticker.setdefault(tr["ticker"], set()).add(tr["date"])

    # Latest execution price per ticker as provisional fallback if Yahoo Finance lacks a brand-new/typo ticker
    provisional_prices: dict[str, float] = {}
    for tr in active_trades:
        if tr.get("price", 0) > 0 and tr.get("side") in {"BUY", "SELL"}:
            provisional_prices[tr["ticker"]] = float(tr["price"])

    if args.end_date:
        eval_date = args.end_date
    elif args.demo:
        eval_date = "2026-12-21"
    else:
        eval_date = datetime.now(JST).strftime("%Y-%m-%d")

    end_date = eval_date
    if battle.get("endDate") and end_date > battle["endDate"]:
        end_date = battle["endDate"]

    warnings: list[str] = []
    as_of_map: dict[str, str] = {}
    if args.demo:
        prices, usdjpy = build_demo_market_data(tickers, start_date, end_date)
    else:
        try:
            prices, usdjpy, warnings, as_of_map = fetch_live_market_data(
                tickers,
                start_date,
                end_date,
                provisional_prices=provisional_prices,
                split_dates_by_ticker=split_dates_by_ticker,
            )
        except Exception as exc:
            print(
                f"[error] Live price fetch failed ({exc}). Keeping existing dashboard.json untouched.",
                file=sys.stderr,
            )
            raise SystemExit(1) from exc

    dashboard = compute_dashboard(
        validated,
        reports,
        prices,
        usdjpy,
        is_demo=args.demo,
        warnings=warnings,
        as_of_map=as_of_map,
        eval_date=eval_date,
    )
    atomic_write_json(OUTPUT_PATH, dashboard)

    sogo = dashboard["players"]["sogo"]
    rico = dashboard["players"]["rico"]
    sb = dashboard["scoreboard"]
    print(
        f"Generated {OUTPUT_PATH} ({dashboard['meta']['mode']} mode, as of {dashboard['meta']['asOfDate']})\n"
        f"  Sogo: ¥{sogo['totalEquityJpy']:,} ({sogo['totalReturnPct']:+.2f}%) | Cash ¥{sogo['cashJpy']:,}\n"
        f"  Rico: ¥{rico['totalEquityJpy']:,} ({rico['totalReturnPct']:+.2f}%) | Cash ¥{rico['cashJpy']:,}\n"
        f"  Leader: {sb['leaderId']} by ¥{sb['leadAmountJpy']:,} | Daily: {sb['dailyHeadline']}"
    )


if __name__ == "__main__":
    main()
