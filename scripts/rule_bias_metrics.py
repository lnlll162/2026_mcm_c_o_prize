from __future__ import annotations

import argparse
from pathlib import Path
import sys

import numpy as np
import pandas as pd
from scipy.stats import rankdata

# Ensure project root is on sys.path when running as a script
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from src.data import build_alive_sets_and_elim_sets, build_season_frame, infer_key_columns, load_raw_csv
from src.model import ModelConfig, infer_fan_shares_percent


def rank_desc(values: np.ndarray) -> np.ndarray:
    """Rank with larger value = better (rank 1)."""
    # rankdata ranks smallest=1 by default; invert for descending
    return rankdata(-values, method="average")


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--csv", type=str, default=None)
    parser.add_argument("--out", type=str, default="outputs/rule_bias_metrics_by_season.csv")
    parser.add_argument("--min-season", type=int, default=1)
    parser.add_argument("--max-season", type=int, default=34)

    # Model config (Percent rule)
    parser.add_argument("--alpha", type=float, default=0.10)
    parser.add_argument("--lam", type=float, default=1.0)
    parser.add_argument("--beta", type=float, default=0.01)
    parser.add_argument("--delta", type=float, default=0.05)
    parser.add_argument("--max-iter", type=int, default=200)

    args = parser.parse_args()

    cfg = ModelConfig(alpha=args.alpha, lam=args.lam, beta=args.beta, delta=args.delta, max_iter=args.max_iter)

    df = load_raw_csv(args.csv)
    season_col, _, _ = infer_key_columns(df)
    seasons_all = sorted(pd.Series(df[season_col].dropna().unique()).astype(int).tolist())
    seasons = [s for s in seasons_all if int(args.min_season) <= int(s) <= int(args.max_season)]

    rows = []

    for season in seasons:
        season_frame, A, _ = build_season_frame(df, season=int(season))

        df_season = df[df[season_col] == int(season)].copy()
        _, E = build_alive_sets_and_elim_sets(df_season)

        infer_df = infer_fan_shares_percent(season_frame, A, elims={wk: None for wk in A.keys()}, cfg=cfg)
        # NOTE: infer_fan_shares_percent needs elims to optimize; we use real elims from build_season_frame
        # Rebuild with real elims
        season_frame, A, e = build_season_frame(df, season=int(season))
        infer_df = infer_fan_shares_percent(season_frame, A, e, cfg)

        # Attach missing-j marker for skipping
        if "j_is_missing" in season_frame.columns:
            markers = season_frame[["season", "week", "name", "j_is_missing"]].drop_duplicates()
            infer_df = infer_df.merge(markers, on=["season", "week", "name"], how="left")
        else:
            infer_df["j_is_missing"] = 0

        week_rows = []
        for wk, df_w in infer_df.groupby("week"):
            wk = int(wk)

            # Skip weeks where judge share is missing (align with evaluation policy)
            if "j_is_missing" in df_w.columns and int(df_w["j_is_missing"].max()) == 1:
                continue
            if "j" in df_w.columns and df_w["j"].isna().all():
                continue

            alive = A.get(wk) or []
            if not alive:
                continue

            E_w = [str(x) for x in (E.get(wk) or [])]
            if len(E_w) == 0:
                continue

            # Align to alive set
            df_w = df_w.set_index("name").reindex(alive).reset_index()
            df_w["j"] = pd.to_numeric(df_w["j"], errors="coerce")
            df_w["p"] = pd.to_numeric(df_w["p"], errors="coerce")
            if df_w["j"].isna().all() or df_w["p"].isna().all():
                continue

            j = df_w["j"].astype(float).to_numpy()
            p = df_w["p"].astype(float).to_numpy()

            rj = rank_desc(j)
            rf = rank_desc(p)
            mean_abs_rank_gap = float(np.mean(np.abs(rf - rj)))

            # Worst mismatch: who is worst by judge vs worst by fan (smaller j/p means worse)
            judge_worst_name = str(df_w.loc[int(np.nanargmin(j)), "name"])
            fan_worst_name = str(df_w.loc[int(np.nanargmin(p)), "name"])
            worst_mismatch = int(judge_worst_name != fan_worst_name)

            # Judge-preferred eliminated: exists i in E_w and k not in E_w s.t. j_i > j_k
            elim_mask = df_w["name"].astype(str).isin(set(E_w)).to_numpy()
            if elim_mask.any() and (~elim_mask).any():
                best_j_elim = float(np.nanmax(j[elim_mask]))
                worst_j_surv = float(np.nanmin(j[~elim_mask]))
                judge_preferred_elim = int(best_j_elim > worst_j_surv)
            else:
                judge_preferred_elim = float("nan")

            week_rows.append({
                "week": wk,
                "alive_n": int(len(alive)),
                "elim_n": int(len(E_w)),
                "mean_abs_rank_gap": mean_abs_rank_gap,
                "worst_mismatch": worst_mismatch,
                "judge_preferred_elim": judge_preferred_elim,
            })

        wk_df = pd.DataFrame(week_rows)
        if wk_df.empty:
            rows.append({
                "season": int(season),
                "weeks_used": 0,
                "mean_abs_rank_gap": float("nan"),
                "worst_mismatch_rate": float("nan"),
                "judge_preferred_elim_rate": float("nan"),
            })
            continue

        rows.append({
            "season": int(season),
            "weeks_used": int(len(wk_df)),
            "mean_abs_rank_gap": float(wk_df["mean_abs_rank_gap"].mean()),
            "worst_mismatch_rate": float(wk_df["worst_mismatch"].mean()),
            "judge_preferred_elim_rate": float(pd.to_numeric(wk_df["judge_preferred_elim"], errors="coerce").mean()),
        })

        print(f"season {season}: weeks_used={rows[-1]['weeks_used']}")

    out_df = pd.DataFrame(rows).sort_values("season")
    out_path = Path(args.out)
    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_df.to_csv(out_path, index=False)
    print(f"Wrote: {out_path}")


if __name__ == "__main__":
    main()
