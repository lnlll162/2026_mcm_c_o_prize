from __future__ import annotations

import argparse
from pathlib import Path

import numpy as np
import pandas as pd


def _seg_label(season: int) -> str:
    return "S01_27" if int(season) <= 27 else "S28_PLUS"


def _agg(df: pd.DataFrame, label: str) -> dict:
    return {
        "segment": label,
        "seasons": int(df["season"].nunique()) if not df.empty else 0,
        "weeks_used_sum": int(df["weeks_used"].sum()) if not df.empty else 0,
        "mean_abs_rank_gap": float(df["mean_abs_rank_gap"].mean()) if not df.empty else float("nan"),
        "worst_mismatch_rate": float(df["worst_mismatch_rate"].mean()) if not df.empty else float("nan"),
        "judge_preferred_elim_rate": float(df["judge_preferred_elim_rate"].mean()) if not df.empty else float("nan"),
    }


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--in", dest="inp", type=str, default="outputs/rule_bias_metrics_by_season.csv")
    parser.add_argument("--out-summary", type=str, default="outputs/rule_bias_metrics_summary.csv")
    parser.add_argument("--out-top5", type=str, default="outputs/rule_bias_top5_seasons.csv")
    parser.add_argument("--topk", type=int, default=5)
    parser.add_argument("--score", type=str, default="severity", choices=["severity", "mean_abs_rank_gap", "worst_mismatch_rate", "judge_preferred_elim_rate"])

    args = parser.parse_args()

    df = pd.read_csv(args.inp)
    df = df.copy()
    df["segment"] = df["season"].astype(int).apply(_seg_label)

    # A simple overall "controversy" score for ranking seasons
    df["severity"] = (
        2.0 * df["judge_preferred_elim_rate"].astype(float)
        + 1.0 * df["worst_mismatch_rate"].astype(float)
        + 0.1 * df["mean_abs_rank_gap"].astype(float)
    )

    summary_rows = [
        _agg(df, "ALL"),
        _agg(df[df["segment"] == "S01_27"], "S01_27"),
        _agg(df[df["segment"] == "S28_PLUS"], "S28_PLUS"),
    ]

    out_summary = Path(args.out_summary)
    out_summary.parent.mkdir(parents=True, exist_ok=True)
    pd.DataFrame(summary_rows).to_csv(out_summary, index=False)

    score_col = str(args.score)
    topk = int(args.topk)

    top5 = df.sort_values([score_col, "season"], ascending=[False, True]).head(topk)
    out_top5 = Path(args.out_top5)
    out_top5.parent.mkdir(parents=True, exist_ok=True)
    top5[[
        "season",
        "segment",
        "weeks_used",
        "mean_abs_rank_gap",
        "worst_mismatch_rate",
        "judge_preferred_elim_rate",
        "severity",
    ]].to_csv(out_top5, index=False)

    print(f"Wrote: {out_summary}")
    print(f"Wrote: {out_top5}")


if __name__ == "__main__":
    main()
