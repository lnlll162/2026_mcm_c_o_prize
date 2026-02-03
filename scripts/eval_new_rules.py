from __future__ import annotations

import argparse
from dataclasses import dataclass
from pathlib import Path
import sys
from typing import Dict, List, Optional, Tuple

import numpy as np
import pandas as pd

# Ensure project root is on sys.path when running as a script
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from src.data import build_alive_sets_and_elim_sets, build_season_frame, infer_key_columns, load_raw_csv
from src.model import ModelConfig, infer_fan_shares_percent


@dataclass(frozen=True)
class NewRuleConfig:
    alpha_start: float = 0.40
    alpha_end: float = 0.10
    save_switch_season: int = 28  # S0


def alpha_schedule(week: int, W: int, alpha_start: float, alpha_end: float) -> float:
    if W <= 1:
        return float(alpha_end)
    t = float(week - 1) / float(W - 1)
    return float(alpha_start + (alpha_end - alpha_start) * t)


def apply_new_rule_week(
    df_w: pd.DataFrame,
    *,
    alpha_w: float,
    use_save: bool,
) -> List[str]:
    """Return predicted eliminated names for this week (size 1).

    Assumes single-elimination week.
    """

    # Compute combined score under dynamic alpha
    C = alpha_w * df_w["j"].to_numpy(dtype=float) + (1.0 - alpha_w) * df_w["p"].to_numpy(dtype=float)
    df_w = df_w.copy()
    df_w["C_new"] = C

    # Bottom-two by combined
    bottom2 = df_w.sort_values("C_new", ascending=True).head(2)
    if len(bottom2) < 2 or not use_save:
        # no save or insufficient size
        worst = df_w.sort_values("C_new", ascending=True).head(1)["name"].astype(str).tolist()
        return worst

    # Save the one with higher judge share j
    bottom2_sorted = bottom2.sort_values("j", ascending=True)  # lower j is worse
    elim_name = bottom2_sorted.head(1)["name"].astype(str).iloc[0]
    return [str(elim_name)]


def compute_controversy_flags(
    df_w: pd.DataFrame,
    elim_names: List[str],
) -> Tuple[float, float]:
    """Return (judge_preferred_elim, worst_mismatch) for this week.

    - judge_preferred_elim: exists eliminated i and survivor k with j_i > j_k
    - worst_mismatch: argmin j != argmin p

    Returns NaN if cannot be computed.
    """

    if df_w.empty:
        return (float("nan"), float("nan"))

    j = pd.to_numeric(df_w["j"], errors="coerce").astype(float).to_numpy()
    p = pd.to_numeric(df_w["p"], errors="coerce").astype(float).to_numpy()

    if np.isnan(j).all() or np.isnan(p).all():
        return (float("nan"), float("nan"))

    judge_worst = str(df_w.iloc[int(np.nanargmin(j))]["name"])
    fan_worst = str(df_w.iloc[int(np.nanargmin(p))]["name"])
    worst_mismatch = float(int(judge_worst != fan_worst))

    elim_set = set([str(x) for x in elim_names])
    elim_mask = df_w["name"].astype(str).isin(elim_set).to_numpy()

    if elim_mask.any() and (~elim_mask).any():
        best_j_elim = float(np.nanmax(j[elim_mask]))
        worst_j_surv = float(np.nanmin(j[~elim_mask]))
        judge_preferred_elim = float(int(best_j_elim > worst_j_surv))
    else:
        judge_preferred_elim = float("nan")

    return (judge_preferred_elim, worst_mismatch)


def eval_one_season_new_rule(
    df: pd.DataFrame,
    season: int,
    cfg_model: ModelConfig,
    cfg_rule: NewRuleConfig,
) -> dict:
    season_frame, A, e_real = build_season_frame(df, season=season)

    season_col, _, _ = infer_key_columns(df)
    df_season = df[df[season_col] == season].copy()
    _, E_real = build_alive_sets_and_elim_sets(df_season)

    infer_df = infer_fan_shares_percent(season_frame, A, e_real, cfg_model)

    # Attach missing-j marker for skipping
    if "j_is_missing" in season_frame.columns:
        markers = season_frame[["season", "week", "name", "j_is_missing"]].drop_duplicates()
        infer_df = infer_df.merge(markers, on=["season", "week", "name"], how="left")
    else:
        infer_df["j_is_missing"] = 0

    weeks = sorted(infer_df["week"].dropna().astype(int).unique().tolist())
    W = len(weeks)

    week_rows = []

    for wk in weeks:
        df_w = infer_df[infer_df["week"].astype(int) == int(wk)].copy()

        # skip missing-j weeks (align with rest of project)
        if "j_is_missing" in df_w.columns and int(df_w["j_is_missing"].max()) == 1:
            continue
        if "j" in df_w.columns and df_w["j"].isna().all():
            continue

        # Only evaluate single-elimination weeks for Judges' Save simulation
        E_w_real = [str(x) for x in (E_real.get(int(wk)) or [])]
        if len(E_w_real) != 1:
            continue

        alpha_w = alpha_schedule(int(wk), W, cfg_rule.alpha_start, cfg_rule.alpha_end)
        use_save = bool(season >= int(cfg_rule.save_switch_season))

        E_w_pred = apply_new_rule_week(df_w, alpha_w=alpha_w, use_save=use_save)

        judge_pref, worst_mis = compute_controversy_flags(df_w, E_w_pred)

        week_rows.append({
            "week": int(wk),
            "alpha_w": float(alpha_w),
            "use_save": int(use_save),
            "elim_real": E_w_real[0],
            "elim_pred": E_w_pred[0] if E_w_pred else "",
            "match_real": int(E_w_pred[0] == E_w_real[0]) if E_w_pred else 0,
            "judge_preferred_elim": judge_pref,
            "worst_mismatch": worst_mis,
        })

    wk_df = pd.DataFrame(week_rows)

    return {
        "season": int(season),
        "weeks_used": int(len(wk_df)),
        "match_rate": float(wk_df["match_real"].mean()) if not wk_df.empty else float("nan"),
        "judge_preferred_elim_rate": float(pd.to_numeric(wk_df["judge_preferred_elim"], errors="coerce").mean()) if not wk_df.empty else float("nan"),
        "worst_mismatch_rate": float(pd.to_numeric(wk_df["worst_mismatch"], errors="coerce").mean()) if not wk_df.empty else float("nan"),
    }


def add_segment_rows(per_season: pd.DataFrame) -> pd.DataFrame:
    def agg(df_seg: pd.DataFrame, label: str) -> dict:
        return {
            "season": label,
            "weeks_used": int(df_seg["weeks_used"].sum()),
            "match_rate": float(df_seg["match_rate"].mean(skipna=True)),
            "judge_preferred_elim_rate": float(df_seg["judge_preferred_elim_rate"].mean(skipna=True)),
            "worst_mismatch_rate": float(df_seg["worst_mismatch_rate"].mean(skipna=True)),
        }

    seg1 = per_season[per_season["season"].astype(int) <= 27]
    seg2 = per_season[per_season["season"].astype(int) >= 28]

    rows = [
        agg(per_season, "ALL"),
        agg(seg1, "S01_27"),
        agg(seg2, "S28_PLUS"),
    ]

    return pd.concat([per_season, pd.DataFrame(rows)], ignore_index=True)


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--csv", type=str, default=None)
    parser.add_argument("--out", type=str, default="outputs/new_rule_metrics.csv")
    parser.add_argument("--min-season", type=int, default=1)
    parser.add_argument("--max-season", type=int, default=34)

    # Base inference config (percent)
    parser.add_argument("--alpha", type=float, default=0.10)
    parser.add_argument("--lam", type=float, default=1.0)
    parser.add_argument("--beta", type=float, default=0.01)
    parser.add_argument("--delta", type=float, default=0.05)
    parser.add_argument("--max-iter", type=int, default=200)

    # New rule config
    parser.add_argument("--alpha-start", type=float, default=0.40)
    parser.add_argument("--alpha-end", type=float, default=0.10)
    parser.add_argument("--save-switch-season", type=int, default=28)

    args = parser.parse_args()

    cfg_model = ModelConfig(alpha=args.alpha, lam=args.lam, beta=args.beta, delta=args.delta, max_iter=args.max_iter)
    cfg_rule = NewRuleConfig(alpha_start=args.alpha_start, alpha_end=args.alpha_end, save_switch_season=args.save_switch_season)

    df = load_raw_csv(args.csv)

    rows = []
    for s in range(int(args.min_season), int(args.max_season) + 1):
        try:
            rows.append(eval_one_season_new_rule(df, int(s), cfg_model, cfg_rule))
            print(f"season {s}: ok")
        except Exception as ex:
            rows.append({
                "season": int(s),
                "weeks_used": 0,
                "match_rate": float("nan"),
                "judge_preferred_elim_rate": float("nan"),
                "worst_mismatch_rate": float("nan"),
                "error": f"{type(ex).__name__}: {ex}",
            })
            print(f"season {s}: ERROR {type(ex).__name__}: {ex}")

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

