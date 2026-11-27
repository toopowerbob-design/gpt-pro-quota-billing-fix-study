#!/usr/bin/env python3
"""Independent verification script for gpt-pro-quota-billing-fix-study.

Recomputes every API USD figure and extrapolated monthly multiple directly from
prices-frozen.json and data/*.tsv using Python 3 stdlib only.
"""
from __future__ import annotations

import csv
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
DATA = ROOT / "data"
MONTHLY_WEEKS = 4.3
PRO_MONTHLY_USD = 500.0
TOL = 1e-6


def load_prices() -> dict:
    return json.loads((ROOT / "prices-frozen.json").read_text(encoding="utf-8"))


def calc_api_usd(prices: dict, model: str, uncached: int, cached: int, output: int) -> float:
    p = prices["models"][model]["api_standard_usd"]["short"]
    return (
        uncached * p["uncached_input"]
        + cached * p["cached_input"]
        + output * p["output"]
    ) / 1_000_000.0


def verify_windows_tsv(prices: dict, filename: str, model: str, expected_paired_rows: int) -> int:
    path = DATA / filename
    checked = 0
    paired = 0
    with path.open(encoding="utf-8") as f:
        for row in csv.DictReader(f, delimiter="\t"):
            inp = int(row["input"])
            cached = int(row["cached"])
            uncached = int(row["uncached"])
            output = int(row["output_including_reasoning"])
            assert inp - cached == uncached, f"{filename}: input - cached != uncached"
            calc = calc_api_usd(prices, model, uncached, cached, output)
            reported_low = float(row["api_usd_low"])
            assert abs(calc - reported_low) <= TOL, (
                f"{filename} {row['window_id']} lag={row['lag_seconds']} {row['bound']}: "
                f"calc={calc:.8f} vs api_usd_low={reported_low:.8f}"
            )
            if row["record_type"] == "quota_window":
                paired += 1
                exp_weekly = calc * 100.0
                exp_mult = exp_weekly * MONTHLY_WEEKS / PRO_MONTHLY_USD
                assert abs(exp_weekly - float(row["weekly_api_usd_low"])) <= 1e-4
                assert abs(exp_mult - float(row["monthly_api_value_per_subscription_usd1_low"])) <= 1e-4
            checked += 1
    assert paired == expected_paired_rows, (
        f"{filename}: expected {expected_paired_rows} paired rows, got {paired}"
    )
    print(f"OK {filename}: verified {checked} rows ({paired} paired full-point rows), model={model}")
    return checked


def verify_prefix_1124(prices: dict) -> int:
    path = DATA / "prefix_1124_sol_cold_pooled_replay.tsv"
    checked = 0
    with path.open(encoding="utf-8") as f:
        for row in csv.DictReader(f, delimiter="\t"):
            inp = int(row["input"])
            cached = int(row["cache_read"])
            output = int(row["output"])
            calc = calc_api_usd(prices, "gpt-6.2-sol", inp - cached, cached, output)
            reported = float(row["api_usd"])
            assert abs(calc - reported) <= TOL, (
                f"prefix_1124 {row['attempt']} lag={row['lag_s']} {row['bound']}: "
                f"calc={calc:.8f} vs reported={reported:.8f}"
            )
            checked += 1
    print(f"OK prefix_1124_sol_cold_pooled_replay.tsv: verified {checked} rows")
    return checked


def verify_trends(prices: dict) -> int:
    path = DATA / "sol_hot_adjacent_trends.tsv"
    checked = 0
    with path.open(encoding="utf-8") as f:
        for row in csv.DictReader(f, delimiter="\t"):
            inp = int(row["input_tokens"])
            cached = int(row["cached_tokens"])
            output = int(row["output_tokens"])
            calc = calc_api_usd(prices, "gpt-6.2-sol", inp - cached, cached, output)
            reported = float(row["api_usd"])
            assert abs(calc - reported) <= 1e-4, (
                f"sol_hot_adjacent_trends {row['interval']}: calc={calc:.6f} vs {reported:.6f}"
            )
            checked += 1
    print(f"OK sol_hot_adjacent_trends.tsv: verified {checked} rows")
    return checked


def main() -> int:
    prices = load_prices()
    total = 0
    total += verify_windows_tsv(prices, "postfix_astra_cold_windows.tsv", "gpt-6.2-astra", expected_paired_rows=16)
    total += verify_windows_tsv(prices, "postfix_sol_cold_windows.tsv", "gpt-6.2-sol", expected_paired_rows=8)
    total += verify_windows_tsv(prices, "postfix_sol_hot_windows.tsv", "gpt-6.2-sol", expected_paired_rows=8)
    total += verify_prefix_1124(prices)
    total += verify_trends(prices)
    print(f"ALL VERIFIED: {total} rows matched frozen API pricing within tolerance {TOL}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
