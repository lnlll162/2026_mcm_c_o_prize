from __future__ import annotations

import argparse
from pathlib import Path
import sys

import numpy as np
import pandas as pd

# Ensure project root is on sys.path when running as a script
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from src.data import build_season_frame, infer_key_columns, load_raw_csv


def summarize_season(df: pd.DataFrame, season: int) -> dict:
    season_frame, A, e = build_season_frame(df, season=season)

    weeks = sorted(A.keys())
    W = len(weeks)

    # A_w sanity: should be non-increasing
    alive_sizes = [len(A[wk]) for wk in weeks]
    non_increasing = all(a >= b for a, b in zip(alive_sizes, alive_sizes[1:]))

    # e(w) coverage
    elim_unique_weeks = [wk for wk in weeks if e.get(wk) is not None]

    # multi-elimination weeks
    # infer from A_w size drops: drop size indicates number of eliminations between weeks
    drops = [max(0, alive_sizes[i] - alive_sizes[i + 1]) for i in range(len(alive_sizes) - 1)]
    multi_elim_weeks = int(sum(1 for d in drops if d >= 2))
    parsed_elim_entries = int(sum(drops))

    # j missing coverage (no imputation)
    if "j_is_missing" in season_frame.columns:
        missing_by_week = (
            season_frame.groupby("week")["j_is_missing"].max().reindex(weeks).fillna(0).astype(int)
        )
        n_missing_j_weeks = int(missing_by_week.sum())
    else:
        n_missing_j_weeks = 0

    # detect missing judge totals directly from S
    s_sum_by_week = (
        season_frame.groupby("week")["S"].sum().reindex(weeks).fillna(0.0)
    )
    n_zero_s_weeks = int((s_sum_by_week <= 0).sum())

    # Any weird increases?
    n_increase_steps = sum(1 for a, b in zip(alive_sizes, alive_sizes[1:]) if b > a)

    # Combine warnings
    warn = []
    if not non_increasing:
        warn.append("alive_increases")
    if n_zero_s_weeks > 0:
        warn.append("zero_judge_sum_weeks")
    if len(elim_unique_weeks) == 0:
        warn.append("no_unique_elims")

    return {
        "season": int(season),
        "weeks": int(W),
        "contestants_week1": int(alive_sizes[0]) if alive_sizes else 0,
        "unique_elim_weeks": int(len(elim_unique_weeks)),
        "parsed_elim_entries": int(parsed_elim_entries),
        "multi_elim_weeks": int(multi_elim_weeks),
        "missing_j_weeks": int(n_missing_j_weeks),
        "zero_judge_sum_weeks": int(n_zero_s_weeks),
        "alive_increase_steps": int(n_increase_steps),
        "warnings": ";".join(warn),
    }


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--csv", type=str, default=None, help="Path to CSV (default: project root CSV)")
    parser.add_argument("--out", type=str, default="outputs/qa_summary.csv")
    parser.add_argument("--min-season", type=int, default=None)
    parser.add_argument("--max-season", type=int, default=None)
    args = parser.parse_args()

    df = load_raw_csv(args.csv)
    season_col, _, _ = infer_key_columns(df)

    seasons = sorted(pd.Series(df[season_col].dropna().unique()).astype(int).tolist())
    if args.min_season is not None:
        seasons = [s for s in seasons if s >= int(args.min_season)]
    if args.max_season is not None:
        seasons = [s for s in seasons if s <= int(args.max_season)]

    rows = []
    for s in seasons:
        try:
            rows.append(summarize_season(df, s))
        except Exception as ex:
            rows.append({
                "season": int(s),
                "weeks": np.nan,
                "contestants_week1": np.nan,
                "unique_elim_weeks": np.nan,
                "imputed_j_weeks": np.nan,
                "zero_judge_sum_weeks": np.nan,
                "alive_increase_steps": np.nan,
                "warnings": f"ERROR:{type(ex).__name__}",
            })

    out_df = pd.DataFrame(rows).sort_values("season")

    out_path = Path(args.out)
    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_df.to_csv(out_path, index=False)

    # Console summary
    n_seasons = len(out_df)
    n_err = int(out_df["warnings"].astype(str).str.startswith("ERROR:").sum())
    n_warn = int((out_df["warnings"].astype(str) != "") .sum())
    print(f"Wrote {out_path}  seasons={n_seasons}  seasons_with_warnings={n_warn}  errors={n_err}")


if __name__ == "__main__":
    main()
