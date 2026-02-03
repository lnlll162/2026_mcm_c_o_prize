from __future__ import annotations

import argparse
from pathlib import Path
import sys

import numpy as np
import pandas as pd

# Ensure project root is on sys.path
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from src.data import build_alive_sets_and_elim_sets, build_season_frame, infer_key_columns, load_raw_csv
from src.model import ModelConfig, infer_fan_shares_percent


def bottom_k(names: list[str], scores: np.ndarray, k: int) -> set[str]:
    if k <= 0:
        return set()
    k = min(k, len(names))
    idx = np.argsort(scores)[:k]
    return {names[i] for i in idx}


def scores_from_j(j: np.ndarray, mode: str) -> np.ndarray:
    """Convert j vector to a score used for ranking (lower => more likely eliminated)."""
    if mode == "share":
        return j
    if mode == "rank":
        # rank small j => small score
        order = np.argsort(j)
        ranks = np.empty_like(order)
        ranks[order] = np.arange(len(j), dtype=float)
        return ranks
    if mode == "zscore":
        mu = float(np.nanmean(j))
        sd = float(np.nanstd(j))
        if sd <= 0:
            return np.zeros_like(j)
        return (j - mu) / sd
    raise ValueError(f"Unknown j mode: {mode}")


def eval_bottom_nk(
    alive: dict[int, list[str]],
    elim_sets: dict[int, list[str]],
    score_by_week: dict[int, np.ndarray],
    j_missing_by_week: dict[int, int],
    k_extra: int,
) -> tuple[int, float, float]:
    hit_all = []
    hit_rate = []

    for wk, names in alive.items():
        if int(j_missing_by_week.get(wk, 0)) == 1:
            continue
        E = [str(x) for x in (elim_sets.get(wk) or [])]
        N = len(E)
        if N == 0:
            continue
        scores = score_by_week.get(wk)
        if scores is None or len(scores) != len(names):
            continue

        pred = bottom_k(names, scores, k=N + int(k_extra))
        elim = set(E)
        inter = elim.intersection(pred)

        hit_all.append(int(len(inter) == len(elim)))
        hit_rate.append(float(len(inter) / len(elim)))

    if not hit_all:
        return (0, float("nan"), float("nan"))

    return (len(hit_all), float(np.mean(hit_all)), float(np.mean(hit_rate)))


def segment_label(season: int) -> str:
    return "S01_27" if season <= 27 else "S28_PLUS"


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--csv", type=str, default=None)
    parser.add_argument("--min-season", type=int, default=1)
    parser.add_argument("--max-season", type=int, default=34)

    # p inference hyperparams
    parser.add_argument("--alpha", type=float, default=0.10)
    parser.add_argument("--lam", type=float, default=1.0)
    parser.add_argument("--beta", type=float, default=0.01)
    parser.add_argument("--delta", type=float, default=0.05)
    parser.add_argument("--max-iter", type=int, default=150)

    # diagnostics settings
    parser.add_argument("--k-max", type=int, default=3, help="Evaluate bottom-(N+k) for k=0..k-max")
    parser.add_argument("--out", type=str, default="outputs/diagnostics_summary.csv")
    args = parser.parse_args()

    df = load_raw_csv(args.csv)
    season_col, _, _ = infer_key_columns(df)
    seasons_all = sorted(pd.Series(df[season_col].dropna().unique()).astype(int).tolist())
    seasons = [s for s in seasons_all if int(args.min_season) <= s <= int(args.max_season)]

    cfg = ModelConfig(alpha=float(args.alpha), lam=float(args.lam), beta=float(args.beta), delta=float(args.delta), max_iter=int(args.max_iter))

    rows = []

    # We'll compute per season once (infer p_hat), then summarize for multiple diagnostics.
    for s in seasons:
        try:
            season_frame, A_single, e = build_season_frame(df, season=s)
            df_season = df[df[season_col] == s].copy()
            A, E = build_alive_sets_and_elim_sets(df_season)

            infer_df = infer_fan_shares_percent(season_frame, A_single, e, cfg)

            # maps and missing week flags
            j_map = {(int(r.week), str(r.name)): float(r.j) if pd.notna(r.j) else np.nan for r in season_frame.itertuples(index=False)}
            p_map = {(int(r.week), str(r.name)): float(r.p) if pd.notna(r.p) else np.nan for r in infer_df.itertuples(index=False)}
            miss_map = {(int(r.week), str(r.name)): int(getattr(r, 'j_is_missing', 0)) for r in season_frame.itertuples(index=False)}

            j_missing_by_week: dict[int, int] = {}
            for wk in A.keys():
                flags = [miss_map.get((wk, n), 0) for n in A[wk]]
                j_missing_by_week[wk] = int(max(flags) if flags else 0)

            # score vectors
            j_vec_by_week: dict[int, np.ndarray] = {}
            p_vec_by_week: dict[int, np.ndarray] = {}
            for wk, names in A.items():
                jv = np.array([j_map.get((wk, n), np.nan) for n in names], dtype=float)
                pv = np.array([p_map.get((wk, n), np.nan) for n in names], dtype=float)
                # for safety
                j_vec_by_week[wk] = jv
                p_vec_by_week[wk] = pv

            for k_extra in range(0, int(args.k_max) + 1):
                # p-only
                weeks_used, p_all, p_rate = eval_bottom_nk(A, E, p_vec_by_week, j_missing_by_week, k_extra=k_extra)

                # j-only variants
                for j_mode in ["share", "rank", "zscore"]:
                    score_by_week = {wk: scores_from_j(j_vec_by_week[wk], j_mode) for wk in A.keys()}
                    wj, j_all, j_rate = eval_bottom_nk(A, E, score_by_week, j_missing_by_week, k_extra=k_extra)

                    rows.append({
                        "season": int(s),
                        "segment": segment_label(int(s)),
                        "k_extra": int(k_extra),
                        "j_mode": j_mode,
                        "weeks_used": int(wj),
                        "j_only_all": j_all,
                        "j_only_rate": j_rate,
                        "p_only_all": p_all,
                        "p_only_rate": p_rate,
                    })

            print(f"season {s}: ok")
        except Exception as ex:
            print(f"season {s}: ERROR {type(ex).__name__}: {ex}")

    diag = pd.DataFrame(rows)

    # Aggregate summary (ALL / S01_27 / S28_PLUS)
    def agg(df_seg: pd.DataFrame, label: str) -> pd.DataFrame:
        g = df_seg.groupby(["k_extra", "j_mode"], as_index=False).agg({
            "weeks_used": "sum",
            "j_only_all": "mean",
            "j_only_rate": "mean",
            "p_only_all": "mean",
            "p_only_rate": "mean",
        })
        g.insert(0, "segment", label)
        return g

    all_summary = agg(diag, "ALL")
    s1 = agg(diag[diag["segment"] == "S01_27"], "S01_27")
    s2 = agg(diag[diag["segment"] == "S28_PLUS"], "S28_PLUS")

    out = pd.concat([all_summary, s1, s2], ignore_index=True)
    out_path = Path(args.out)
    out_path.parent.mkdir(parents=True, exist_ok=True)
    out.to_csv(out_path, index=False)

    print(f"Wrote: {out_path}")


if __name__ == "__main__":
    main()
