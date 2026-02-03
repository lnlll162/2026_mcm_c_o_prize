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
    idx = np.argsort(scores)[:k]
    return set([names[i] for i in idx])


def evaluate_bottomn_from_scores(
    alive: dict[int, list[str]],
    elim_sets: dict[int, list[str]],
    score_by_week: dict[int, np.ndarray],
    j_missing_by_week: dict[int, int],
) -> tuple[int, float, float]:
    """Return (weeks_used, hit_all_mean, hit_rate_mean) for bottom-N.

    Policy: skip weeks with missing j (j_missing_by_week[w]==1).
    """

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
        pred = bottom_k(names, scores, k=N)
        elim = set(E)
        inter = elim.intersection(pred)
        hit_all.append(int(len(inter) == N))
        hit_rate.append(float(len(inter) / N))

    if not hit_all:
        return (0, float("nan"), float("nan"))

    return (len(hit_all), float(np.mean(hit_all)), float(np.mean(hit_rate)))


def eval_one_season(df: pd.DataFrame, season: int, cfg: ModelConfig) -> dict:
    season_frame, A_single, e = build_season_frame(df, season=season)

    season_col, _, _ = infer_key_columns(df)
    df_season = df[df[season_col] == season].copy()
    A, E = build_alive_sets_and_elim_sets(df_season)

    # Infer p_hat (uses e(w) where available)
    infer_df = infer_fan_shares_percent(season_frame, A_single, e, cfg)

    # Align vectors per week
    j_map = {(int(r.week), str(r.name)): float(r.j) if pd.notna(r.j) else np.nan for r in season_frame.itertuples(index=False)}
    p_map = {(int(r.week), str(r.name)): float(r.p) if pd.notna(r.p) else np.nan for r in infer_df.itertuples(index=False)}
    missing_map = {(int(r.week), str(r.name)): int(r.j_is_missing) if hasattr(r, "j_is_missing") else 0 for r in season_frame.itertuples(index=False)}

    j_missing_by_week: dict[int, int] = {}
    for wk in A.keys():
        # if any row flags missing, treat whole week missing
        vals = [missing_map.get((wk, n), 0) for n in A[wk]]
        j_missing_by_week[wk] = int(max(vals) if vals else 0)

    score_j: dict[int, np.ndarray] = {}
    score_p: dict[int, np.ndarray] = {}

    for wk, names in A.items():
        jv = np.array([j_map.get((wk, n), np.nan) for n in names], dtype=float)
        pv = np.array([p_map.get((wk, n), np.nan) for n in names], dtype=float)
        score_j[wk] = jv
        score_p[wk] = pv

    wj, j_all, j_rate = evaluate_bottomn_from_scores(A, E, score_j, j_missing_by_week)
    wp, p_all, p_rate = evaluate_bottomn_from_scores(A, E, score_p, j_missing_by_week)

    return {
        "season": int(season),
        "weeks_used": int(wj),
        "j_only_all": j_all,
        "j_only_rate": j_rate,
        "p_only_all": p_all,
        "p_only_rate": p_rate,
    }


def aggregate(df: pd.DataFrame, label: str) -> dict:
    return {
        "segment": label,
        "weeks_used": int(df["weeks_used"].sum()),
        "j_only_all": float(df["j_only_all"].mean(skipna=True)),
        "j_only_rate": float(df["j_only_rate"].mean(skipna=True)),
        "p_only_all": float(df["p_only_all"].mean(skipna=True)),
        "p_only_rate": float(df["p_only_rate"].mean(skipna=True)),
    }


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--csv", type=str, default=None)
    parser.add_argument("--alpha", type=float, default=0.1, help="Alpha used only for inferring p_hat; not used in j-only/p-only scoring.")
    parser.add_argument("--lam", type=float, default=1.0)
    parser.add_argument("--beta", type=float, default=0.01)
    parser.add_argument("--delta", type=float, default=0.05)
    parser.add_argument("--max-iter", type=int, default=200)
    parser.add_argument("--min-season", type=int, default=1)
    parser.add_argument("--max-season", type=int, default=34)
    parser.add_argument("--out", type=str, default="outputs/j_power_report.csv")
    parser.add_argument("--out-worst", type=str, default="outputs/j_power_worst_seasons.csv")
    args = parser.parse_args()

    df = load_raw_csv(args.csv)
    season_col, _, _ = infer_key_columns(df)
    seasons_all = sorted(pd.Series(df[season_col].dropna().unique()).astype(int).tolist())
    seasons = [s for s in seasons_all if int(args.min_season) <= s <= int(args.max_season)]

    cfg = ModelConfig(alpha=float(args.alpha), lam=args.lam, beta=args.beta, delta=args.delta, max_iter=args.max_iter)

    rows = []
    for s in seasons:
        try:
            rows.append(eval_one_season(df, s, cfg))
            print(f"season {s}: ok")
        except Exception as ex:
            rows.append({
                "season": int(s),
                "weeks_used": 0,
                "j_only_all": float("nan"),
                "j_only_rate": float("nan"),
                "p_only_all": float("nan"),
                "p_only_rate": float("nan"),
                "error": f"{type(ex).__name__}: {ex}",
            })
            print(f"season {s}: ERROR {type(ex).__name__}: {ex}")

    per = pd.DataFrame(rows)
    if "error" not in per.columns:
        per["error"] = ""

    report_rows = [
        aggregate(per, "ALL"),
        aggregate(per[per["season"] <= 27], "S01_27"),
        aggregate(per[per["season"] >= 28], "S28_PLUS"),
    ]

    report = pd.DataFrame(report_rows)
    out_path = Path(args.out)
    out_path.parent.mkdir(parents=True, exist_ok=True)
    report.to_csv(out_path, index=False)

    # Worst seasons for j-only (by j_only_all)
    worst = per.sort_values("j_only_all", ascending=True).head(10)
    out_worst = Path(args.out_worst)
    out_worst.parent.mkdir(parents=True, exist_ok=True)
    worst.to_csv(out_worst, index=False)

    print(f"Wrote: {out_path}")
    print(f"Wrote: {out_worst}")


if __name__ == "__main__":
    main()
