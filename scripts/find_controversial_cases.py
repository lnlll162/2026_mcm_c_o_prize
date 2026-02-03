from __future__ import annotations

import argparse
from pathlib import Path
import sys

import numpy as np
import pandas as pd
from scipy.stats import rankdata

# Ensure project root is on sys.path
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from src.data import build_alive_sets_and_elim_sets, build_season_frame, infer_key_columns, load_raw_csv
from src.model import ModelConfig, infer_fan_shares_percent


def _rank_desc(x: np.ndarray) -> np.ndarray:
    return rankdata(-x, method="average")


def _mean_abs_rank_gap(j: np.ndarray, p: np.ndarray) -> float:
    rj = _rank_desc(j)
    rp = _rank_desc(p)
    return float(np.mean(np.abs(rj - rp)))


def _judge_preferred_elim(df_w: pd.DataFrame, elim_set: list[str]) -> float:
    elim = set(str(x) for x in elim_set)
    if not elim:
        return float("nan")

    mask_elim = df_w["name"].astype(str).isin(elim)
    if not mask_elim.any() or mask_elim.all():
        return float("nan")

    j = df_w["j"].astype(float)
    best_j_elim = float(j[mask_elim].max())
    worst_j_surv = float(j[~mask_elim].min())
    return float(best_j_elim > worst_j_surv)


def _worst_mismatch(df_w: pd.DataFrame) -> float:
    # lower is worse
    judge_worst = str(df_w.loc[df_w["j"].astype(float).idxmin(), "name"])
    fan_worst = str(df_w.loc[df_w["p"].astype(float).idxmin(), "name"])
    return float(judge_worst != fan_worst)


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--csv", type=str, default=None)
    parser.add_argument("--out", type=str, default="outputs/case_candidates.csv")
    parser.add_argument("--out-dir", type=str, default="outputs")

    parser.add_argument("--min-season", type=int, default=1)
    parser.add_argument("--max-season", type=int, default=34)

    # Model config
    parser.add_argument("--alpha", type=float, default=0.10)
    parser.add_argument("--lam", type=float, default=1.0)
    parser.add_argument("--beta", type=float, default=0.01)
    parser.add_argument("--delta", type=float, default=0.05)
    parser.add_argument("--max-iter", type=int, default=200)

    # Selection
    parser.add_argument("--top-k", type=int, default=2)

    args = parser.parse_args()

    cfg = ModelConfig(alpha=args.alpha, lam=args.lam, beta=args.beta, delta=args.delta, max_iter=args.max_iter)

    df = load_raw_csv(args.csv)
    season_col, _, _ = infer_key_columns(df)

    seasons_all = sorted(pd.Series(df[season_col].dropna().unique()).astype(int).tolist())
    seasons = [s for s in seasons_all if int(args.min_season) <= int(s) <= int(args.max_season)]

    rows = []
    for s in seasons:
        season_frame, A, e = build_season_frame(df, season=int(s))
        df_season = df[df[season_col] == int(s)].copy()
        _, E = build_alive_sets_and_elim_sets(df_season)

        infer_df = infer_fan_shares_percent(season_frame, A, e, cfg)

        # attach missing marker
        if "j_is_missing" in season_frame.columns:
            markers = season_frame[["season", "week", "name", "j_is_missing"]].drop_duplicates()
            infer_df = infer_df.merge(markers, on=["season", "week", "name"], how="left")
        else:
            infer_df["j_is_missing"] = 0

        for wk, df_w in infer_df.groupby("week"):
            wk = int(wk)
            elim_set = [str(x) for x in (E.get(wk) or [])]
            if len(elim_set) == 0:
                continue

            if int(df_w["j_is_missing"].max()) == 1:
                continue
            if df_w["j"].isna().all():
                continue

            df_w = df_w[["name", "j", "p"]].copy()
            df_w["j"] = pd.to_numeric(df_w["j"], errors="coerce")
            df_w["p"] = pd.to_numeric(df_w["p"], errors="coerce")
            if df_w[["j", "p"]].isna().any().any():
                df_w = df_w.dropna(subset=["j", "p"]).copy()
            if df_w.empty:
                continue

            gap = _mean_abs_rank_gap(df_w["j"].to_numpy(), df_w["p"].to_numpy())
            mismatch = _worst_mismatch(df_w)
            jpe = _judge_preferred_elim(df_w, elim_set)

            # Simple severity score: prioritize judge-preferred elimination, then mismatch, then rank gap
            severity = 2.0 * (0.0 if np.isnan(jpe) else jpe) + 1.0 * (0.0 if np.isnan(mismatch) else mismatch) + 0.1 * gap

            rows.append({
                "season": int(s),
                "week": int(wk),
                "elim_set": "|".join(sorted(set(elim_set))),
                "alive_n": int(len(df_w)),
                "mean_abs_rank_gap": float(gap),
                "worst_mismatch": float(mismatch),
                "judge_preferred_elim": float(jpe),
                "severity": float(severity),
            })

        print(f"season {s}: scanned")

    cand = pd.DataFrame(rows)
    if cand.empty:
        print("No candidates found.")
        return

    cand = cand.sort_values(["severity", "season", "week"], ascending=[False, True, True])

    out_path = Path(args.out)
    out_path.parent.mkdir(parents=True, exist_ok=True)
    cand.to_csv(out_path, index=False)
    print(f"Wrote: {out_path}")

    topk = int(args.top_k)
    top = cand.head(topk)

    # Generate plots for the selected top-k weeks (one season at a time for simplicity)
    for r in top.itertuples(index=False):
        cmd = f"python scripts/analyze_cases.py --season {int(r.season)} --out-dir {str(Path(args.out_dir))}"
        print(f"Next: run {cmd} and inspect week {int(r.week)} (elim={r.elim_set}).")


if __name__ == "__main__":
    main()
