from __future__ import annotations

import argparse
from pathlib import Path
import sys

import pandas as pd

# Ensure project root is on sys.path
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from src.data import build_alive_sets_and_elim_sets, build_season_frame, load_raw_csv
from src.eval import evaluate_bottom_n, evaluate_topk
from src.model import ModelConfig, infer_fan_shares_percent, infer_fan_shares_rank


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--season", type=int, required=True)
    parser.add_argument("--csv", type=str, default=None)
    parser.add_argument("--out-dir", type=str, default="outputs")

    # Model config
    parser.add_argument("--alpha", type=float, default=0.10)
    parser.add_argument("--lam", type=float, default=1.0)
    parser.add_argument("--beta", type=float, default=0.01)
    parser.add_argument("--delta", type=float, default=0.05)
    parser.add_argument("--max-iter", type=int, default=200)

    # Eval config
    parser.add_argument("--k-extra", type=int, default=1)

    args = parser.parse_args()

    out_dir = Path(args.out_dir)

    df = load_raw_csv(args.csv)
    season_frame, A, e = build_season_frame(df, season=args.season)
    _, E = build_alive_sets_and_elim_sets(df[df["season"] == args.season])

    cfg = ModelConfig(alpha=args.alpha, lam=args.lam, beta=args.beta, delta=args.delta, max_iter=args.max_iter)

    # --- Percent Rule ---
    print("Running Percent rule...")
    percent_df = infer_fan_shares_percent(season_frame, A, e, cfg)

    # Bottom-N metrics (handles multi-elimination weeks)
    percent_metrics = evaluate_bottom_n(percent_df, E, skip_missing_j=True)

    # Top-k metrics (single-elimination weeks only)
    percent_topk = evaluate_topk(percent_df, e, skip_missing_j=True)

    top1_percent = float(percent_topk["top1_correct"].mean()) if "top1_correct" in percent_topk.columns else float("nan")
    top2_percent = float(percent_topk["top2_correct"].mean()) if "top2_correct" in percent_topk.columns else float("nan")

    percent_summary = {
        "rule": "percent",
        "bottomN_all": percent_metrics["bottomN_hit_all"].mean(),
        "bottomN_rate": percent_metrics["bottomN_hit_rate"].mean(),
        "top1": top1_percent,
        "top2": top2_percent,
        "weeks_evaluable_bottomN": len(percent_metrics),
        "weeks_evaluable_topk": len(percent_topk),
    }

    # --- Rank Rule ---
    print("Running Rank rule...")
    rank_df = infer_fan_shares_rank(season_frame, A, e, cfg)

    # For rank, higher R means worse. evaluate_bottom_n/evaluate_topk assume smaller C is worse,
    # so use C = -R for evaluation.
    rank_eval_df = rank_df.assign(C=-rank_df["R"])

    # Bottom-N metrics (handles multi-elimination weeks)
    rank_metrics = evaluate_bottom_n(rank_eval_df, E, skip_missing_j=True)

    # Top-k metrics (single-elimination weeks only)
    rank_topk = evaluate_topk(rank_eval_df, e, skip_missing_j=True)

    top1_rank = float(rank_topk["top1_correct"].mean()) if "top1_correct" in rank_topk.columns else float("nan")
    top2_rank = float(rank_topk["top2_correct"].mean()) if "top2_correct" in rank_topk.columns else float("nan")

    rank_summary = {
        "rule": "rank",
        "bottomN_all": rank_metrics["bottomN_hit_all"].mean(),
        "bottomN_rate": rank_metrics["bottomN_hit_rate"].mean(),
        "top1": top1_rank,
        "top2": top2_rank,
        "weeks_evaluable_bottomN": len(rank_metrics),
        "weeks_evaluable_topk": len(rank_topk),
    }

    # --- Output ---
    summary_df = pd.DataFrame([percent_summary, rank_summary])
    out_path = out_dir / f"rules_comparison_season_{args.season}.csv"
    summary_df.to_csv(out_path, index=False)

    print("\n--- Comparison Summary ---")
    print(summary_df.to_string(index=False))
    print(f"\nWrote: {out_path}")


if __name__ == "__main__":
    main()
