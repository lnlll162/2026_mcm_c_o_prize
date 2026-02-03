from __future__ import annotations

import argparse
from pathlib import Path
import sys

import numpy as np
import pandas as pd

# Ensure project root is on sys.path when running as a script
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from src.data import (
    build_alive_sets_and_elim_sets,
    build_season_frame,
    infer_key_columns,
    load_raw_csv,
)
from src.eval import evaluate_bottom_n, evaluate_topk
from src.model import ModelConfig, infer_fan_shares_percent, infer_fan_shares_rank


def _safe_mean(series: pd.Series) -> float:
    if series is None or series.empty:
        return float("nan")
    return float(series.mean())


def eval_one_season(
    df: pd.DataFrame,
    season: int,
    cfg: ModelConfig,
    k_extra: int,
    rule: str,
) -> dict:
    season_frame, A, e = build_season_frame(df, season=season)

    season_col, _, _ = infer_key_columns(df)
    df_season = df[df[season_col] == season].copy()
    _, E = build_alive_sets_and_elim_sets(df_season)

    if rule == "percent":
        infer_df = infer_fan_shares_percent(season_frame, A, e, cfg)
    elif rule == "rank":
        rank_df = infer_fan_shares_rank(season_frame, A, e, cfg)
        infer_df = rank_df.assign(C=-rank_df["R"])
    else:
        raise ValueError(f"Unknown rule: {rule}")

    # Attach missing-j marker for evaluators
    if "j_is_missing" in season_frame.columns:
        markers = season_frame[["season", "week", "name", "j_is_missing"]].drop_duplicates()
        infer_df = infer_df.merge(markers, on=["season", "week", "name"], how="left")

    topk = evaluate_topk(infer_df, e, skip_missing_j=True)
    bottomn = evaluate_bottom_n(infer_df, E, skip_missing_j=True)

    # Evaluate bottom-(N+k) by reusing bottom-N output with a simple adjustment:
    # We keep bottom-N as-is in src.eval; for k_extra>0, we recompute here from infer_df.
    # This keeps eval.py small and makes k explicit in outputs.
    if k_extra != 0:
        rows = []
        for wk, df_w in infer_df.groupby("week"):
            wk = int(wk)
            if "j_is_missing" in df_w.columns and int(df_w["j_is_missing"].max()) == 1:
                continue
            E_w = [str(x) for x in (E.get(wk) or [])]
            N = len(E_w)
            if N == 0:
                continue
            pred = (
                df_w.sort_values("C", ascending=True)["name"].astype(str).head(N + int(k_extra)).tolist()
            )
            inter = set(E_w).intersection(set(pred))
            rows.append({
                "week": wk,
                "elim_n": N,
                "bottomNk_hit_all": int(len(inter) == N),
                "bottomNk_hit_rate": float(len(inter) / N),
            })
        bottomnk = pd.DataFrame(rows)
        bottomN_all = _safe_mean(bottomnk["bottomNk_hit_all"]) if not bottomnk.empty else float("nan")
        bottomN_rate = _safe_mean(bottomnk["bottomNk_hit_rate"]) if not bottomnk.empty else float("nan")
        bottomN_weeks = int(len(bottomnk)) if not bottomnk.empty else 0
    else:
        bottomN_all = _safe_mean(bottomn["bottomN_hit_all"]) if not bottomn.empty else float("nan")
        bottomN_rate = _safe_mean(bottomn["bottomN_hit_rate"]) if not bottomn.empty else float("nan")
        bottomN_weeks = int(len(bottomn)) if not bottomn.empty else 0

    return {
        "season": int(season),
        "rule": rule,
        "k_extra": int(k_extra),
        "topk_weeks": int(len(topk)) if not topk.empty else 0,
        "top1": _safe_mean(topk["top1_correct"]) if not topk.empty else float("nan"),
        "top2": _safe_mean(topk["top2_correct"]) if not topk.empty else float("nan"),
        "bottomN_weeks": int(bottomN_weeks),
        "bottomN_all": float(bottomN_all),
        "bottomN_rate": float(bottomN_rate),
    }


def add_segment_rows(per_season: pd.DataFrame) -> pd.DataFrame:
    def agg(df_seg: pd.DataFrame, label: str) -> dict:
        return {
            "season": label,
            "rule": df_seg["rule"].iloc[0] if not df_seg.empty else "",
            "k_extra": int(df_seg["k_extra"].iloc[0]) if not df_seg.empty else 0,
            "topk_weeks": int(df_seg["topk_weeks"].sum()),
            "top1": float(df_seg["top1"].mean(skipna=True)),
            "top2": float(df_seg["top2"].mean(skipna=True)),
            "bottomN_weeks": int(df_seg["bottomN_weeks"].sum()),
            "bottomN_all": float(df_seg["bottomN_all"].mean(skipna=True)),
            "bottomN_rate": float(df_seg["bottomN_rate"].mean(skipna=True)),
        }

    per_season_numeric = per_season[per_season["season"].apply(lambda x: isinstance(x, (int, np.integer)) or str(x).isdigit())].copy()

    rows = []
    for rule in sorted(per_season_numeric["rule"].dropna().unique().tolist()):
        df_rule = per_season_numeric[per_season_numeric["rule"] == rule]
        seg1 = df_rule[df_rule["season"].astype(int) <= 27]
        seg2 = df_rule[df_rule["season"].astype(int) >= 28]
        rows.extend([
            agg(df_rule, "ALL"),
            agg(seg1, "S01_27"),
            agg(seg2, "S28_PLUS"),
        ])

    return pd.concat([per_season, pd.DataFrame(rows)], ignore_index=True)


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--csv", type=str, default=None, help="Path to CSV (default: project root CSV)")
    parser.add_argument("--out", type=str, default="outputs/all_seasons_metrics.csv")
    parser.add_argument("--min-season", type=int, default=1)
    parser.add_argument("--max-season", type=int, default=34)

    parser.add_argument("--alpha", type=float, default=0.10)
    parser.add_argument("--lam", type=float, default=1.0)
    parser.add_argument("--beta", type=float, default=0.01)
    parser.add_argument("--delta", type=float, default=0.05)
    parser.add_argument("--max-iter", type=int, default=200)

    parser.add_argument("--k-extra", type=int, default=1, help="Main evaluation uses bottom-(N+1). Use 0/2 for sensitivity.")

    args = parser.parse_args()

    cfg = ModelConfig(alpha=args.alpha, lam=args.lam, beta=args.beta, delta=args.delta, max_iter=args.max_iter)

    df = load_raw_csv(args.csv)

    seasons = list(range(int(args.min_season), int(args.max_season) + 1))
    rows = []
    for s in seasons:
        for rule in ["percent", "rank"]:
            try:
                rows.append(eval_one_season(df, s, cfg, k_extra=int(args.k_extra), rule=rule))
                print(f"season {s} ({rule}): ok")
            except Exception as ex:
                rows.append({
                    "season": int(s),
                    "rule": rule,
                    "k_extra": int(args.k_extra),
                    "topk_weeks": 0,
                    "top1": float("nan"),
                    "top2": float("nan"),
                    "bottomN_weeks": 0,
                    "bottomN_all": float("nan"),
                    "bottomN_rate": float("nan"),
                    "error": f"{type(ex).__name__}: {ex}",
                })
                print(f"season {s} ({rule}): ERROR {type(ex).__name__}: {ex}")

    out_df = pd.DataFrame(rows)

    if "error" not in out_df.columns:
        out_df["error"] = ""

    seg_df = add_segment_rows(out_df[out_df["season"].apply(lambda x: isinstance(x, (int, np.integer)) or str(x).isdigit())].copy())
    seg_df.loc[seg_df["season"].astype(str).isin(["ALL", "S01_27", "S28_PLUS"]), "error"] = ""

    out_path = Path(args.out)
    out_path.parent.mkdir(parents=True, exist_ok=True)
    seg_df.to_csv(out_path, index=False)

    print(f"Wrote: {out_path}")


if __name__ == "__main__":
    main()
