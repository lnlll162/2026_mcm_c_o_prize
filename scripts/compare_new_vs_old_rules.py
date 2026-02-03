from __future__ import annotations

import argparse
from pathlib import Path
import sys

import numpy as np
import pandas as pd

# Ensure project root is on sys.path
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from src.data import (
    build_alive_sets_and_elim_sets,
    build_season_frame,
    infer_key_columns,
    load_raw_csv,
)
from src.model import ModelConfig, infer_fan_shares_percent


# --- Rule Definitions ---

def alpha_schedule(week: int, W: int, alpha_start: float, alpha_end: float) -> float:
    if W <= 1: return float(alpha_end)
    t = float(week - 1) / float(W - 1)
    return float(alpha_start + (alpha_end - alpha_start) * t)


def get_elim_baseline(df_w: pd.DataFrame, alpha_fixed: float) -> list[str]:
    """Simulate elimination under the baseline (fixed alpha, no save)."""
    if df_w.empty: return []
    C = alpha_fixed * df_w["j"].to_numpy(dtype=float) + (1.0 - alpha_fixed) * df_w["p"].to_numpy(dtype=float)
    df_w = df_w.copy()
    df_w["C_old"] = C
    return df_w.sort_values("C_old", ascending=True).head(1)["name"].astype(str).tolist()


def get_elim_new_rule(df_w: pd.DataFrame, alpha_w: float, use_save: bool) -> tuple[list[str], bool, bool]:
    """Simulate elimination under the new rule (dynamic alpha + save)."""
    if df_w.empty: return [], False, False

    C = alpha_w * df_w["j"].to_numpy(dtype=float) + (1.0 - alpha_w) * df_w["p"].to_numpy(dtype=float)
    df_w = df_w.copy()
    df_w["C_new"] = C

    bottom2 = df_w.sort_values("C_new", ascending=True).head(2)
    elim_no_save = bottom2.head(1)["name"].astype(str).tolist()

    if len(bottom2) < 2 or not use_save:
        return elim_no_save, False, False

    bottom2_sorted_by_j = bottom2.sort_values("j", ascending=True)
    elim_with_save = bottom2_sorted_by_j.head(1)["name"].astype(str).tolist()

    save_triggered = True
    save_effective = (elim_with_save[0] != elim_no_save[0])

    return elim_with_save, save_triggered, save_effective


def was_controversial(df_w: pd.DataFrame, elim_names: list[str]) -> bool | None:
    """Check for judge-preferred elimination controversy."""
    if not elim_names or df_w.empty: return None

    j = pd.to_numeric(df_w["j"], errors="coerce").astype(float).to_numpy()
    elim_set = set([str(x) for x in elim_names])
    elim_mask = df_w["name"].astype(str).isin(elim_set).to_numpy()

    if elim_mask.any() and (~elim_mask).any():
        best_j_elim = np.nanmax(j[elim_mask])
        worst_j_surv = np.nanmin(j[~elim_mask])
        return bool(best_j_elim > worst_j_surv)
    return None


# --- Main Evaluation Loop ---

def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--csv", type=str, default=None)
    parser.add_argument("--out", type=str, default="outputs/rule_comparison.csv")
    parser.add_argument("--min-season", type=int, default=1)
    parser.add_argument("--max-season", type=int, default=34)

    # p-hat inference config
    parser.add_argument("--p-inf-alpha", type=float, default=0.10)

    # Rule configs
    parser.add_argument("--alpha-start", type=float, default=0.40)
    parser.add_argument("--alpha-end", type=float, default=0.10)
    parser.add_argument("--save-switch-season", type=int, default=28, help="S0 for Judges' Save")

    args = parser.parse_args()

    cfg_model = ModelConfig(alpha=args.p_inf_alpha)
    df = load_raw_csv(args.csv)

    all_seasons_rows = []

    for season in range(int(args.min_season), int(args.max_season) + 1):
        try:
            season_frame, A, e_real = build_season_frame(df, season=season)
            _, E_real = build_alive_sets_and_elim_sets(df[df["season"] == season])

            # Infer p_hat based on historical data
            infer_df = infer_fan_shares_percent(season_frame, A, e_real, cfg_model)

            weeks = sorted(infer_df["week"].dropna().astype(int).unique().tolist())
            W = len(weeks)

            for wk in weeks:
                df_w = infer_df[infer_df["week"] == wk].copy()
                if df_w["j"].isna().all() or len(E_real.get(wk, [])) != 1:
                    continue

                # Simulate both rules
                elim_old = get_elim_baseline(df_w, alpha_fixed=0.10)
                alpha_w = alpha_schedule(wk, W, args.alpha_start, args.alpha_end)
                use_save = bool(season >= args.save_switch_season)
                elim_new, save_trig, save_eff = get_elim_new_rule(df_w, alpha_w, use_save)

                # Measure outcomes
                controversy_old = was_controversial(df_w, elim_old)
                controversy_new = was_controversial(df_w, elim_new)

                all_seasons_rows.append({
                    "season": season, "week": wk,
                    "elim_old": elim_old[0] if elim_old else None,
                    "elim_new": elim_new[0] if elim_new else None,
                    "elim_changed": int(elim_old != elim_new),
                    "save_triggered": int(save_trig),
                    "save_effective": int(save_eff),
                    "controversy_old": controversy_old,
                    "controversy_new": controversy_new,
                    "controversy_reduced": int(controversy_old and not controversy_new),
                })
            print(f"Season {season}: OK")
        except Exception as e:
            print(f"Season {season}: FAILED ({e})")

    # --- Analysis and Output ---
    results_df = pd.DataFrame(all_seasons_rows)
    results_df["is_s28_plus"] = (results_df["season"] >= 28).astype(int)

    def summarize(df_group, label):
        if df_group.empty: return None
        return {
            "segment": label,
            "weeks_analyzed": len(df_group),
            "elim_changed_rate": df_group["elim_changed"].mean(),
            "save_triggered_count": df_group["save_triggered"].sum(),
            "save_effective_rate": df_group[df_group["save_triggered"] == 1]["save_effective"].mean() if df_group["save_triggered"].sum() > 0 else 0,
            "controversy_rate_old": df_group["controversy_old"].mean(),
            "controversy_rate_new": df_group["controversy_new"].mean(),
            "controversy_reduced_rate": df_group[df_group["controversy_old"] == 1]["controversy_reduced"].mean() if df_group["controversy_old"].sum() > 0 else 0,
        }

    summary_rows = [
        summarize(results_df, "ALL"),
        summarize(results_df[results_df["is_s28_plus"] == 0], "S01-27"),
        summarize(results_df[results_df["is_s28_plus"] == 1], "S28-PLUS"),
    ]
    summary_df = pd.DataFrame([row for row in summary_rows if row is not None])

    out_path = Path(args.out)
    out_path.parent.mkdir(parents=True, exist_ok=True)
    summary_df.to_csv(out_path, index=False, float_format="%.4f")

    print("\n--- Rule Comparison Summary ---")
    print(summary_df.to_string(index=False))
    print(f"\nWrote summary to: {out_path}")

if __name__ == "__main__":
    main()

