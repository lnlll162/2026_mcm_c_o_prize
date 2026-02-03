from __future__ import annotations

import argparse
from pathlib import Path
import sys

import pandas as pd

# Ensure project root is on sys.path when running as a script
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from src.data import build_alive_sets_and_elim_sets, build_season_frame, infer_key_columns, load_raw_csv
from src.eval import evaluate_bottom_n, evaluate_topk
from src.model import ModelConfig, infer_fan_shares_percent


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--season", type=int, required=True)
    parser.add_argument("--csv", type=str, default=None, help="Path to CSV (default: project root CSV)")
    parser.add_argument("--alpha", type=float, default=0.5)
    parser.add_argument("--lam", type=float, default=1.0)
    parser.add_argument("--beta", type=float, default=0.01)
    parser.add_argument("--delta", type=float, default=0.05)
    parser.add_argument("--max-iter", type=int, default=500)
    parser.add_argument("--out", type=str, default="outputs")
    args = parser.parse_args()

    df = load_raw_csv(args.csv)

    # Build judge shares + alive sets + (single-elim) e(w)
    season_frame, A, e = build_season_frame(df, season=args.season)

    # Build multi-elimination sets E_w
    season_col, _, _ = infer_key_columns(df)
    df_season = df[df[season_col] == args.season].copy()
    _, E = build_alive_sets_and_elim_sets(df_season)

    cfg = ModelConfig(alpha=args.alpha, lam=args.lam, beta=args.beta, delta=args.delta, max_iter=args.max_iter)
    infer_df = infer_fan_shares_percent(season_frame, A, e, cfg)

    # Attach judge-share missing markers for interpretability
    marker_cols = ["j_is_missing"]
    if all(c in season_frame.columns for c in marker_cols):
        markers = season_frame[["season", "week", "name"] + marker_cols].drop_duplicates()
        infer_df = infer_df.merge(markers, on=["season", "week", "name"], how="left")

    # Metrics (skip weeks where j is missing)
    metrics_topk = evaluate_topk(infer_df, e, skip_missing_j=True)
    metrics_bottomn = evaluate_bottom_n(infer_df, E, skip_missing_j=True)

    # Merge metrics (outer on week)
    # Note: if one side is empty, it may not even have a 'week' column.
    if metrics_topk.empty and metrics_bottomn.empty:
        metrics = pd.DataFrame(columns=["week"])
    elif metrics_topk.empty:
        metrics = metrics_bottomn.copy()
    elif metrics_bottomn.empty:
        metrics = metrics_topk.copy()
    else:
        metrics = pd.merge(metrics_topk, metrics_bottomn, on="week", how="outer")

    out_dir = Path(args.out)
    out_dir.mkdir(parents=True, exist_ok=True)

    infer_path = out_dir / f"season_{args.season}_infer.csv"
    metrics_path = out_dir / f"season_{args.season}_metrics.csv"

    infer_df.to_csv(infer_path, index=False)
    metrics.to_csv(metrics_path, index=False)

    # Quick console summary
    parts = []
    if not metrics_topk.empty:
        parts.append(f"top1={metrics_topk['top1_correct'].mean():.3f}")
        parts.append(f"top2={metrics_topk['top2_correct'].mean():.3f}")
    if not metrics_bottomn.empty:
        parts.append(f"bottomN_all={metrics_bottomn['bottomN_hit_all'].mean():.3f}")
        parts.append(f"bottomN_rate={metrics_bottomn['bottomN_hit_rate'].mean():.3f}")

    if parts:
        print(f"Season {args.season}: " + " ".join(parts))
    else:
        print(f"Season {args.season}: no evaluable weeks.")

    print(f"Wrote: {infer_path}")
    print(f"Wrote: {metrics_path}")


if __name__ == "__main__":
    main()
