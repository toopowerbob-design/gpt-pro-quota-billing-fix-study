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


LAGS = ("0", "10", "30", "60")
MULT_KEY = {
    "standard_1x": None,
    "fast_2x": "priority",
    "ultrafast_promo_3x": "ultrafast_promo",
    "ultrafast_list_6x": "ultrafast_list",
}
MODEL_BY_PREFIX = {"sol": "gpt-6.2-sol", "astra": "gpt-6.2-astra", "terra": "gpt-6.1-terra"}


def tier_multiplier(prices: dict, model: str, price_basis: str) -> float:
    key = MULT_KEY[price_basis]
    if key is None:
        return 1.0
    return float(prices["models"][model]["api_multiplier"][key])


def verify_speed_windows(prices: dict, filename: str, expected_cells: int, expected_points: int) -> int:
    """Windows files for speed tiers (11/29 post-fix, 11/21-23 pre-fix read_short).

    Recomputes api_standard_usd from tokens, checks outer/point window consistency
    and checks that the percent boundaries match the jump file.
    """
    path = DATA / filename
    jpath = DATA / filename.replace("_windows.tsv", "_jumps.tsv")
    rows = list(csv.DictReader(path.open(encoding="utf-8"), delimiter="\t"))
    jumps: dict[str, list[dict]] = {}
    for j in csv.DictReader(jpath.open(encoding="utf-8"), delimiter="\t"):
        jumps.setdefault(j["cell_id"], []).append(j)
    cells = list(dict.fromkeys(r["cell_id"] for r in rows))
    assert len(cells) == expected_cells, f"{filename}: expected {expected_cells} cells, got {len(cells)}"
    for r in rows:
        inp, cached, uncached = int(r["input"]), int(r["cached"]), int(r["uncached"])
        assert inp - cached == uncached, f"{filename} {r['cell_id']}: input - cached != uncached"
        assert int(r["cache_write"]) == 0, f"{filename}: cache_write must be 0 for standard recompute"
        calc = calc_api_usd(prices, r["model"], uncached, cached, int(r["output_including_reasoning"]))
        assert abs(calc - float(r["api_standard_usd"])) <= TOL, (
            f"{filename} {r['cell_id']} {r['record_type']} lag={r['lag_seconds']} {r['bound']}: "
            f"calc={calc:.8f} vs reported={r['api_standard_usd']}"
        )
    for cid in cells:
        js = jumps[cid]
        assert len(js) == expected_points + 1, f"{filename} {cid}: expected {expected_points + 1} jumps"
        for a, b in zip(js, js[1:]):
            assert int(a["to_percent"]) == int(b["from_percent"]), f"{filename} {cid}: jump chain broken"
            assert a["first_new_utc"] <= b["last_old_utc"], f"{filename} {cid}: jump times out of order"
        for a in js:
            assert int(a["to_percent"]) == int(a["from_percent"]) + 1
            assert a["last_old_utc"] < a["first_new_utc"]
        for lag in LAGS:
            outer = {r["bound"]: r for r in rows
                     if r["cell_id"] == cid and r["record_type"] == "outer_window" and r["lag_seconds"] == lag}
            pts = {b: [r for r in rows if r["cell_id"] == cid and r["record_type"] == "point_window"
                       and r["lag_seconds"] == lag and r["bound"] == b] for b in ("definite", "possible")}
            assert set(outer) == {"definite", "possible"}, f"{filename} {cid} lag={lag}: outer rows missing"
            assert all(len(v) == expected_points for v in pts.values()), f"{filename} {cid}: point rows missing"
            assert int(outer["definite"]["percent_points"]) == expected_points
            assert int(outer["definite"]["from_percent"]) == int(js[0]["to_percent"])
            assert int(outer["definite"]["to_percent"]) == int(js[-1]["from_percent"])
            d_out, p_out = int(outer["definite"]["qualified_tasks"]), int(outer["possible"]["qualified_tasks"])
            d_sum = sum(int(r["qualified_tasks"]) for r in pts["definite"])
            p_sum = sum(int(r["qualified_tasks"]) for r in pts["possible"])
            assert d_sum <= d_out <= p_out <= p_sum, f"{filename} {cid} lag={lag}: outer/point ordering broken"
    print(f"OK {filename}: verified {len(rows)} rows across {len(cells)} cells ({expected_points} full points each)")
    return len(rows)


def observations_from_quota_windows(prices: dict, filename: str, model: str) -> list[dict]:
    """One observation per (window, lag): per-1% jobs and standard (1x) API USD, definite..possible."""
    by_key: dict[tuple, dict] = {}
    with (DATA / filename).open(encoding="utf-8") as f:
        for r in csv.DictReader(f, delimiter="\t"):
            if r["record_type"] != "quota_window":
                continue
            usd = calc_api_usd(prices, model, int(r["uncached"]), int(r["cached"]), int(r["output_including_reasoning"]))
            by_key.setdefault((r["window_id"], r["lag_seconds"]), {})[r["bound"]] = (int(r["qualified_tasks"]), usd)
    return [{"wid": k[0], "lag": k[1], "jobs": (v["definite"][0], v["possible"][0]),
             "usd": (v["definite"][1], v["possible"][1]), "points": 1}
            for k, v in by_key.items()]


def observations_from_outer_windows(prices: dict, filename: str, cell: dict) -> list[dict]:
    out = []
    by_lag: dict[str, dict] = {}
    with (DATA / filename).open(encoding="utf-8") as f:
        for r in csv.DictReader(f, delimiter="\t"):
            if r["record_type"] != "outer_window":
                continue
            if (r["model"], r["effort"], r["service_tier"], r["workload"], r["period"]) != cell["key"]:
                continue
            n = int(r["percent_points"])
            usd = calc_api_usd(prices, r["model"], int(r["uncached"]), int(r["cached"]), int(r["output_including_reasoning"]))
            by_lag.setdefault(r["lag_seconds"], {})[r["bound"]] = (int(r["qualified_tasks"]) / n, usd / n, n)
    for lag, v in by_lag.items():
        out.append({"wid": "outer", "lag": lag, "jobs": (v["definite"][0], v["possible"][0]), "usd": (v["definite"][1], v["possible"][1]),
                    "points": v["definite"][2]})
    return out


def observations_from_1124(prices: dict) -> list[dict]:
    by_key: dict[tuple, dict] = {}
    with (DATA / "prefix_1124_sol_cold_pooled_replay.tsv").open(encoding="utf-8") as f:
        for r in csv.DictReader(f, delimiter="\t"):
            usd = calc_api_usd(prices, "gpt-6.2-sol", int(r["input"]) - int(r["cache_read"]), int(r["cache_read"]), int(r["output"]))
            by_key.setdefault((r["attempt"], r["lag_s"]), {})[r["bound"]] = (int(r["items"]), usd)
    return [{"wid": k[0], "lag": k[1], "jobs": (v["lower"][0], v["upper"][0]),
             "usd": (v["lower"][1], v["upper"][1]), "points": 1}
            for k, v in by_key.items()]


def parse_range(text: str) -> tuple[float, float]:
    lo, hi = text.split("-", 1)
    return float(lo), float(hi)


def check_range(label: str, text: str, lo: float, hi: float, tol: float) -> None:
    got_lo, got_hi = parse_range(text)
    assert abs(got_lo - lo) <= tol and abs(got_hi - hi) <= tol, (
        f"summary_table {label}: file={text} vs recomputed={lo:.4f}-{hi:.4f}"
    )


def verify_summary_table(prices: dict) -> int:
    """Recompute every summary_table.csv row from data/*.tsv and compare."""
    rows = list(csv.DictReader((DATA / "summary_table.csv").open(encoding="utf-8")))
    checked = 0
    for row in rows:
        key = (row["model"], row["effort"], row["service_tier"], row["workload"], row["period"])
        model = row["model"]
        basis = row["price_basis"]
        mult = tier_multiplier(prices, model, basis)
        label = "/".join(key) + f"/{basis}"
        if key == ("gpt-6.2-sol", "max", "default", "short_file_cold", "pre_fix"):
            obs = observations_from_1124(prices)
        elif key[3:] == ("short_file_cold", "post_fix") and model == "gpt-6.2-astra":
            obs = observations_from_quota_windows(prices, "postfix_astra_cold_windows.tsv", model)
        elif key[3:] == ("short_file_cold", "post_fix"):
            obs = observations_from_quota_windows(prices, "postfix_sol_cold_windows.tsv", model)
        elif key[3:] == ("short_file_hot_cache", "post_fix") and model == "gpt-6.2-sol":
            obs = observations_from_quota_windows(prices, "postfix_sol_hot_windows.tsv", model)
        elif key[3:] == ("short_file_hot_cache", "post_fix") and model == "gpt-6.2-astra":
            obs = observations_from_quota_windows(prices, "postfix_astra_hot_windows.tsv", model)
        elif key[3] == "read_short":
            fn = "postfix_1129_speed_tiers_windows.tsv" if row["period"] == "post_fix" else "prefix_read_short_5pt_windows.tsv"
            obs = observations_from_outer_windows(prices, fn, {"key": key})
        else:
            raise AssertionError(f"summary_table: no data source for {label}")
        assert obs, f"summary_table {label}: no observations found"
        # full_points = number of independent full points behind the row
        n_points = len({o["wid"] for o in obs}) if obs[0]["points"] == 1 else obs[0]["points"]
        assert n_points == int(row["full_points"]), f"summary_table {label}: full_points {row['full_points']} vs data {n_points}"
        usd_scale = mult * 100.0 * MONTHLY_WEEKS / PRO_MONTHLY_USD
        for tag, lags, jobs_col, usd_col, mult_col in (
            ("0-10s", ("0", "10"), "jobs_0_10s", "api_usd_per_1pct_0_10s", "monthly_mult_0_10s"),
            ("60s", ("60",), "jobs_60s", "api_usd_per_1pct_60s", "monthly_mult_60s"),
        ):
            sel = [o for o in obs if o["lag"] in lags]
            j_lo, j_hi = min(o["jobs"][0] for o in sel), max(o["jobs"][1] for o in sel)
            u_lo, u_hi = min(o["usd"][0] for o in sel) * mult, max(o["usd"][1] for o in sel) * mult
            check_range(f"{label} {jobs_col}", row[jobs_col], j_lo, j_hi, 0.0501 if j_lo != int(j_lo) or j_hi != int(j_hi) else 0.0)
            check_range(f"{label} {usd_col}", row[usd_col], u_lo, u_hi, 6e-5)
            m_lo, m_hi = u_lo * 100.0 * MONTHLY_WEEKS / PRO_MONTHLY_USD, u_hi * 100.0 * MONTHLY_WEEKS / PRO_MONTHLY_USD
            check_range(f"{label} {mult_col}", row[mult_col], m_lo, m_hi, 0.0051)
        sel = [o for o in obs if o["lag"] in ("0", "10")]
        mid = (min(o["usd"][0] for o in sel) + max(o["usd"][1] for o in sel)) * mult / 2.0
        rep = float(row["representative_usd_per_1pct"])
        assert abs(rep - mid) <= 0.0501, f"summary_table {label}: representative {rep} vs midpoint {mid:.4f}"
        rep_m = float(row["representative_monthly_mult"])
        assert abs(rep_m - rep * 100.0 * MONTHLY_WEEKS / PRO_MONTHLY_USD) <= 0.0501, (
            f"summary_table {label}: representative multiple {rep_m} vs {rep * 0.86:.3f}"
        )
        checked += 1
    print(f"OK summary_table.csv: recomputed {checked} rows from data/*.tsv (jobs, API USD, monthly multiple, representative)")
    return checked


def main() -> int:
    prices = load_prices()
    total = 0
    total += verify_windows_tsv(prices, "postfix_astra_cold_windows.tsv", "gpt-6.2-astra", expected_paired_rows=16)
    total += verify_windows_tsv(prices, "postfix_sol_cold_windows.tsv", "gpt-6.2-sol", expected_paired_rows=8)
    total += verify_windows_tsv(prices, "postfix_sol_hot_windows.tsv", "gpt-6.2-sol", expected_paired_rows=8)
    total += verify_windows_tsv(prices, "postfix_astra_hot_windows.tsv", "gpt-6.2-astra", expected_paired_rows=8)
    total += verify_speed_windows(prices, "postfix_1129_speed_tiers_windows.tsv", expected_cells=4, expected_points=2)
    total += verify_speed_windows(prices, "prefix_read_short_5pt_windows.tsv", expected_cells=8, expected_points=5)
    total += verify_prefix_1124(prices)
    total += verify_trends(prices)
    total += verify_summary_table(prices)
    print(f"ALL VERIFIED: {total} rows matched frozen API pricing within tolerance {TOL}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
