from __future__ import annotations

import argparse
import json
from pathlib import Path
import sys

import numpy as np
import pandas as pd

# Ensure project root is on sys.path
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from src.data import build_alive_sets_and_elim_sets, build_season_frame, infer_key_columns, load_raw_csv
from src.model import ModelConfig, infer_fan_shares_percent


def frange(start: float, stop: float, step: float) -> list[float]:
    vals: list[float] = []
    x = float(start)
    while x <= float(stop) + 1e-12:
        vals.append(round(float(x), 10))
        x += float(step)
    return vals


def bottom_k_names(df_week: pd.DataFrame, k: int) -> list[str]:
    return df_week.sort_values("C", ascending=True)["name"].astype(str).head(k).tolist()


def season_posthoc_metrics(
    season_cache: pd.DataFrame,
    alive_sets: dict[int, list[str]],
    elim_sets: dict[int, list[str]],
    alpha: float,
    k_extra: int,
) -> tuple[int, float, float]:
    """Compute bottom-N metrics for one season given cached (j,p,j_is_missing).

    Policy: skip weeks where judge share j is missing (j_is_missing==1 or all-j NaN).
    """

    hit_all_list: list[int] = []
    hit_rate_list: list[float] = []

    for wk, alive in alive_sets.items():
        E = [str(x) for x in (elim_sets.get(wk) or [])]
        N = len(E)
        if N == 0:
            continue

        wk_df = season_cache[season_cache["week"] == wk].copy()
        if wk_df.empty:
            continue

        if "j_is_missing" in wk_df.columns and int(wk_df["j_is_missing"].max()) == 1:
            continue
        if "j" in wk_df.columns and wk_df["j"].isna().all():
            continue

        # Align to alive
        wk_df = wk_df.set_index("name").reindex(alive).reset_index()
        wk_df[["j", "p"]] = wk_df[["j", "p"]].fillna(0.0)
        wk_df["C"] = float(alpha) * wk_df["j"].astype(float) + (1.0 - float(alpha)) * wk_df["p"].astype(float)

        pred = set(bottom_k_names(wk_df, k=N + int(k_extra)))
        elim = set(E)
        inter = elim.intersection(pred)

        hit_all_list.append(int(len(inter) == N))
        hit_rate_list.append(float(len(inter) / N))

    weeks = len(hit_all_list)
    if weeks == 0:
        return (0, float("nan"), float("nan"))

    return (weeks, float(np.mean(hit_all_list)), float(np.mean(hit_rate_list)))


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--csv", type=str, default=None)

    # Step 1: cache p_hat once using some base alpha
    parser.add_argument("--base-alpha", type=float, default=0.2)
    parser.add_argument("--lam", type=float, default=1.0)
    parser.add_argument("--beta", type=float, default=0.01)
    parser.add_argument("--delta", type=float, default=0.05)
    parser.add_argument("--max-iter", type=int, default=200)

    # Step 2: scan alphas without re-optimizing
    parser.add_argument("--alpha-start", type=float, default=0.0)
    parser.add_argument("--alpha-stop", type=float, default=1.0)
    parser.add_argument("--alpha-step", type=float, default=0.05)

    parser.add_argument("--min-season", type=int, default=1)
    parser.add_argument("--max-season", type=int, default=34)

    parser.add_argument("--k-extra", type=int, default=1, help="Use bottom-(N+k) for evaluation; main paper uses k=1.")
    parser.add_argument("--objective", type=str, default="bottomN_all", choices=["bottomN_all", "bottomN_rate"])

    parser.add_argument("--out", type=str, default="outputs/alpha_posthoc_metrics.csv")
    parser.add_argument("--best-out", type=str, default="outputs/best_alpha_posthoc.json")
    parser.add_argument(
        "--cache",
        type=str,
        default=None,
        help="Optional cache path. Default: runs/p_cache_base_alpha{base_alpha}.parquet",
    )

    args = parser.parse_args()

    df = load_raw_csv(args.csv)
    season_col, _, _ = infer_key_columns(df)

    seasons_all = sorted(pd.Series(df[season_col].dropna().unique()).astype(int).tolist())
    seasons = [s for s in seasons_all if int(args.min_season) <= s <= int(args.max_season)]

    base_cfg = ModelConfig(
        alpha=float(args.base_alpha),
        lam=float(args.lam),
        beta=float(args.beta),
        delta=float(args.delta),
        max_iter=int(args.max_iter),
    )

    cache_path = Path(args.cache) if args.cache else Path("runs") / f"p_cache_base_alpha{float(args.base_alpha):.2f}.parquet"
    cache_path.parent.mkdir(parents=True, exist_ok=True)

    if cache_path.exists():
        cache_df = pd.read_parquet(cache_path)
        print(f"Loaded cache: {cache_path} rows={len(cache_df)}")
    else:
        cache_rows = []
        for s in seasons:
            season_frame, A, e = build_season_frame(df, season=s)
            df_season = df[df[season_col] == s].copy()
            _, E = build_alive_sets_and_elim_sets(df_season)

            infer_df = infer_fan_shares_percent(season_frame, A, e, base_cfg)

            # Merge missing-j marker into cache
            if "j_is_missing" in season_frame.columns:
                markers = season_frame[["season", "week", "name", "j_is_missing"]].drop_duplicates()
                infer_df = infer_df.merge(markers, on=["season", "week", "name"], how="left")
            else:
                infer_df["j_is_missing"] = 0

            keep = infer_df[["season", "week", "name", "j", "p", "j_is_missing"]].copy()
            keep["elim_n"] = keep["week"].map(lambda w: len(E.get(int(w)) or [])).astype(int)
            keep["elim_set"] = keep["week"].map(lambda w: "|".join(sorted([str(x) for x in (E.get(int(w)) or [])])))
            cache_rows.append(keep)

            print(f"cache season {s}: rows={len(keep)}")

        cache_df = pd.concat(cache_rows, ignore_index=True)
        cache_df.to_parquet(cache_path, index=False)
        print(f"Wrote cache: {cache_path} rows={len(cache_df)}")

    # Build alive sets and elimination sets again for evaluation alignment
    alive_by_season: dict[int, dict[int, list[str]]] = {}
    elimset_by_season: dict[int, dict[int, list[str]]] = {}
    for s in seasons:
        df_season = df[df[season_col] == s].copy()
        A, E = build_alive_sets_and_elim_sets(df_season)
        alive_by_season[s] = A
        elimset_by_season[s] = E

    alphas = frange(args.alpha_start, args.alpha_stop, args.alpha_step)

    rows = []
    for a in alphas:
        per_season = []
        for s in seasons:
            sf = cache_df[cache_df["season"] == s][["week", "name", "j", "p", "j_is_missing"]].copy()
            weeks_used, all_m, rate_m = season_posthoc_metrics(sf, alive_by_season[s], elimset_by_season[s], alpha=float(a), k_extra=int(args.k_extra))
            per_season.append({
                "season": int(s),
                "weeks": int(weeks_used),
                "bottomN_all": all_m,
                "bottomN_rate": rate_m,
            })

        per_df = pd.DataFrame(per_season)

        def agg(df_seg: pd.DataFrame) -> dict:
            return {
                "weeks": int(df_seg["weeks"].sum()),
                "bottomN_all": float(df_seg["bottomN_all"].mean(skipna=True)),
                "bottomN_rate": float(df_seg["bottomN_rate"].mean(skipna=True)),
            }

        all_row = agg(per_df)
        s01_27 = agg(per_df[per_df["season"] <= 27])
        s28_plus = agg(per_df[per_df["season"] >= 28])

        rows.append({
            "alpha": float(a),
            "k_extra": int(args.k_extra),
            "objective": args.objective,
            "ALL_weeks": all_row["weeks"],
            "ALL_bottomN_all": all_row["bottomN_all"],
            "ALL_bottomN_rate": all_row["bottomN_rate"],
            "S01_27_weeks": s01_27["weeks"],
            "S01_27_bottomN_all": s01_27["bottomN_all"],
            "S01_27_bottomN_rate": s01_27["bottomN_rate"],
            "S28_PLUS_weeks": s28_plus["weeks"],
            "S28_PLUS_bottomN_all": s28_plus["bottomN_all"],
            "S28_PLUS_bottomN_rate": s28_plus["bottomN_rate"],
            "base_alpha": float(args.base_alpha),
            "lam": float(args.lam),
            "beta": float(args.beta),
            "delta": float(args.delta),
            "max_iter": int(args.max_iter),
            "cache": str(cache_path).replace("\\", "/"),
        })

        print(f"alpha={a:.3f} ALL_bottomN_all={rows[-1]['ALL_bottomN_all']:.4f} ALL_bottomN_rate={rows[-1]['ALL_bottomN_rate']:.4f}")

    out_df = pd.DataFrame(rows).sort_values("alpha")
    out_path = Path(args.out)
    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_df.to_csv(out_path, index=False)

    obj_col = "ALL_bottomN_all" if args.objective == "bottomN_all" else "ALL_bottomN_rate"
    best_idx = out_df[obj_col].astype(float).idxmax()
    best = out_df.loc[best_idx].to_dict()

    best_out = {
        "best_alpha": float(best["alpha"]),
        "k_extra": int(args.k_extra),
        "objective": args.objective,
        "base_alpha": float(args.base_alpha),
        "metrics": {
            "ALL_bottomN_all": float(best["ALL_bottomN_all"]),
            "ALL_bottomN_rate": float(best["ALL_bottomN_rate"]),
            "S01_27_bottomN_all": float(best["S01_27_bottomN_all"]),
            "S01_27_bottomN_rate": float(best["S01_27_bottomN_rate"]),
            "S28_PLUS_bottomN_all": float(best["S28_PLUS_bottomN_all"]),
            "S28_PLUS_bottomN_rate": float(best["S28_PLUS_bottomN_rate"]),
        },
        "config": {
            "alpha_start": float(args.alpha_start),
            "alpha_stop": float(args.alpha_stop),
            "alpha_step": float(args.alpha_step),
            "k_extra": int(args.k_extra),
            "min_season": int(args.min_season),
            "max_season": int(args.max_season),
            "lam": float(args.lam),
            "beta": float(args.beta),
            "delta": float(args.delta),
            "max_iter": int(args.max_iter),
            "cache": str(cache_path).replace("\\", "/"),
        },
    }

    best_path = Path(args.best_out)
    best_path.parent.mkdir(parents=True, exist_ok=True)
    best_path.write_text(json.dumps(best_out, ensure_ascii=False, indent=2), encoding="utf-8")

    print(f"Wrote: {out_path}")
    print(f"Wrote: {best_path}")
    print(f"Best alpha={best_out['best_alpha']:.3f} by posthoc objective={args.objective}")


if __name__ == "__main__":
    main()
