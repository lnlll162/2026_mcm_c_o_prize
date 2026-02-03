from __future__ import annotations

import argparse
from pathlib import Path
import sys

import matplotlib
matplotlib.use("Agg")

import matplotlib.pyplot as plt
import numpy as np
import pandas as pd
import seaborn as sns
from scipy import stats

# Ensure project root is on sys.path
sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

from src.data import infer_key_columns, load_raw_csv, build_season_frame


def _savefig(path: Path) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    plt.tight_layout()
    plt.savefig(path, dpi=200)
    plt.close()
    print(f"Wrote: {path}")


def _weighted_avg(values: np.ndarray, weights: np.ndarray) -> float:
    m = np.isfinite(values) & np.isfinite(weights)
    if not np.any(m):
        return float("nan")
    w = weights[m]
    if float(w.sum()) <= 0:
        return float("nan")
    return float(np.average(values[m], weights=w))


def _cohen_d(x: np.ndarray, y: np.ndarray) -> float:
    x = x[np.isfinite(x)]
    y = y[np.isfinite(y)]
    if len(x) < 2 or len(y) < 2:
        return float("nan")
    vx = np.var(x, ddof=1)
    vy = np.var(y, ddof=1)
    s = np.sqrt(((len(x) - 1) * vx + (len(y) - 1) * vy) / (len(x) + len(y) - 2))
    if s == 0:
        return float("nan")
    return float((np.mean(x) - np.mean(y)) / s)


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--bootstrap-dir", type=str, default="outputs", help="Directory with bootstrap_season_*.csv files")
    parser.add_argument("--raw-data", type=str, default=None, help="Path to original data CSV")
    parser.add_argument("--out-dir", type=str, default="supplements/problem3_fix/outputs")
    parser.add_argument("--min-industry-size", type=int, default=5, help="Merge industries with fewer contestants than this")
    parser.add_argument("--min-partner-size", type=int, default=5, help="Merge partners with fewer contestants than this")
    parser.add_argument("--max-partner-levels", type=int, default=12, help="Show top-K partner groups by count; rest merged to Other")
    args = parser.parse_args()

    out_dir = Path(args.out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)

    # 1) Load bootstrap results (fan-share estimates)
    bs_files = list(Path(args.bootstrap_dir).glob("bootstrap_season_*.csv"))
    if not bs_files:
        raise SystemExit(f"No bootstrap files found in {args.bootstrap_dir}. Please run scripts/run_bootstrap.py first.")

    bs_df = pd.concat([pd.read_csv(f) for f in bs_files], ignore_index=True)
    required_cols = {"season", "week", "name", "p_mean", "ci_width"}
    missing = required_cols - set(bs_df.columns)
    if missing:
        raise SystemExit(f"Bootstrap files missing required columns: {sorted(missing)}")

    bs_df["weight"] = 1.0 / (bs_df["ci_width"].astype(float) + 1e-6)

    # 2) Load raw data for static features and for judge-share construction
    raw_df = load_raw_csv(args.raw_data)
    season_col, name_col, _ = infer_key_columns(raw_df)

    static_cols = [season_col, name_col, "celebrity_industry", "celebrity_age_during_season", "ballroom_partner"]
    for c in static_cols:
        if c not in raw_df.columns:
            raise SystemExit(f"Raw data missing required column: {c}")

    static_features = raw_df[static_cols].drop_duplicates().copy()
    static_features.rename(columns={season_col: "season", name_col: "name"}, inplace=True)

    # 3) Build judge-share long table (season, week, name, j)
    j_frames = []
    for s in sorted(raw_df[season_col].dropna().unique().astype(int).tolist()):
        season_frame, _, _ = build_season_frame(raw_df, season=int(s))
        j_frames.append(season_frame[["season", "week", "name", "j", "j_is_missing"]])

    j_df = pd.concat(j_frames, ignore_index=True)

    # 4) Merge bootstrap with judge-share and static features
    df = bs_df.merge(j_df, on=["season", "week", "name"], how="left")
    df = df.merge(static_features, on=["season", "name"], how="left")

    # 5) Contestant-level season summaries: fan-share vs judge-share
    def summarize_group(g: pd.DataFrame) -> pd.Series:
        p_bar = _weighted_avg(g["p_mean"].to_numpy(dtype=float), g["weight"].to_numpy(dtype=float))
        # For judge share, use simple mean over weeks where j is available (j not NaN)
        j_vals = g["j"].to_numpy(dtype=float)
        j_bar = float(np.nanmean(j_vals)) if np.any(np.isfinite(j_vals)) else float("nan")
        weeks_survived = int(len(g))
        weeks_j_avail = int(np.isfinite(j_vals).sum())
        return pd.Series({
            "p_bar_weighted": p_bar,
            "j_bar": j_bar,
            "ci_width_mean": float(np.nanmean(g["ci_width"].to_numpy(dtype=float))),
            "weeks_survived": weeks_survived,
            "weeks_j_available": weeks_j_avail,
        })

    summary = df.groupby(["season", "name"], as_index=False).apply(summarize_group)

    summary = summary.merge(static_features, on=["season", "name"], how="left")

    # 6) Industry grouping
    ind_counts = summary["celebrity_industry"].value_counts(dropna=False)
    small_ind = ind_counts[ind_counts < args.min_industry_size].index
    summary["industry_grouped"] = summary["celebrity_industry"].replace(small_ind, "Other")

    # 7) Age binning
    summary["age_bin"] = pd.cut(
        summary["celebrity_age_during_season"],
        bins=[0, 20, 30, 40, 50, 100],
        labels=["<20", "20-30", "30-40", "40-50", "50+"],
    )

    # 8) Partner grouping (A方案：舞伴个体效应)
    partner_counts = summary["ballroom_partner"].value_counts(dropna=False)
    top_partners = partner_counts.head(int(args.max_partner_levels)).index
    summary["partner_grouped"] = np.where(summary["ballroom_partner"].isin(top_partners), summary["ballroom_partner"], "Other")

    # Helper: group summaries for p and j
    def group_stats(group_col: str, value_col: str) -> pd.DataFrame:
        out = summary.groupby(group_col)[value_col].agg(["mean", "std", "count"]).sort_values("count", ascending=False)
        out.index.name = group_col
        return out

    # 9) Save group summary CSVs
    ind_p = group_stats("industry_grouped", "p_bar_weighted")
    ind_j = group_stats("industry_grouped", "j_bar")
    age_p = group_stats("age_bin", "p_bar_weighted")
    age_j = group_stats("age_bin", "j_bar")
    partner_p = group_stats("partner_grouped", "p_bar_weighted")
    partner_j = group_stats("partner_grouped", "j_bar")

    (out_dir / "tables").mkdir(parents=True, exist_ok=True)
    ind_p.to_csv(out_dir / "tables" / "p_by_industry.csv")
    ind_j.to_csv(out_dir / "tables" / "j_by_industry.csv")
    age_p.to_csv(out_dir / "tables" / "p_by_age.csv")
    age_j.to_csv(out_dir / "tables" / "j_by_age.csv")
    partner_p.to_csv(out_dir / "tables" / "p_by_partner.csv")
    partner_j.to_csv(out_dir / "tables" / "j_by_partner.csv")

    # 10) Significance tests: Kruskal for p and j by each grouping
    tests = []
    def kruskal_for(group_col: str, value_col: str) -> tuple[float, float, int]:
        groups = [g[value_col].dropna().to_numpy(dtype=float) for _, g in summary.groupby(group_col) if g[value_col].notna().sum() >= 2]
        if len(groups) < 2:
            return float("nan"), float("nan"), int(len(groups))
        res = stats.kruskal(*groups)
        return float(res.statistic), float(res.pvalue), int(len(groups))

    for feat in ["industry_grouped", "age_bin", "partner_grouped"]:
        for val in ["p_bar_weighted", "j_bar"]:
            stat, pval, k = kruskal_for(feat, val)
            tests.append({"feature": feat, "target": val, "test": "kruskal", "statistic": stat, "p_value": pval, "groups": k})

    sig_out = out_dir / "tables" / "significance_tests_p_vs_j.csv"
    pd.DataFrame(tests).to_csv(sig_out, index=False)
    print(f"Wrote: {sig_out}")

    # 11) Effect-size comparison (p vs j): compute Cohen's d between each group and overall
    effects = []
    def effect_vs_overall(group_col: str, value_col: str) -> None:
        overall = summary[value_col].dropna().to_numpy(dtype=float)
        if len(overall) < 2:
            return
        for gname, g in summary.groupby(group_col):
            x = g[value_col].dropna().to_numpy(dtype=float)
            if len(x) < 2:
                continue
            d = _cohen_d(x, overall)
            effects.append({"feature": group_col, "target": value_col, "group": str(gname), "cohen_d_vs_overall": d, "n_group": int(len(x))})

    for feat in ["industry_grouped", "age_bin", "partner_grouped"]:
        effect_vs_overall(feat, "p_bar_weighted")
        effect_vs_overall(feat, "j_bar")

    eff_out = out_dir / "tables" / "effect_sizes_vs_overall.csv"
    pd.DataFrame(effects).to_csv(eff_out, index=False)
    print(f"Wrote: {eff_out}")

    # 12) Plots
    (out_dir / "figs").mkdir(parents=True, exist_ok=True)
    sns.set_theme(style="whitegrid")

    # Industry: boxplots for p and j
    for val, title, fname in [
        ("p_bar_weighted", "Fan Share by Celebrity Industry", "p_industry_box.png"),
        ("j_bar", "Judge Share by Celebrity Industry", "j_industry_box.png"),
    ]:
        plt.figure(figsize=(10, 6))
        order = ind_p.index if val == "p_bar_weighted" else ind_j.index
        sns.boxplot(data=summary, x=val, y="industry_grouped", order=list(order))
        plt.xlabel(val)
        plt.ylabel("Celebrity Industry")
        plt.title(title)
        _savefig(out_dir / "figs" / fname)

    # Age: barplots for p and j means
    for val, title, fname in [
        ("p_bar_weighted", "Fan Share by Age Group", "p_age_bar.png"),
        ("j_bar", "Judge Share by Age Group", "j_age_bar.png"),
    ]:
        plt.figure(figsize=(8, 5))
        tmp = summary.groupby("age_bin", as_index=False)[val].mean(numeric_only=True)
        sns.barplot(data=tmp, x="age_bin", y=val)
        plt.xlabel("Age Group")
        plt.ylabel(val)
        plt.title(title)
        _savefig(out_dir / "figs" / fname)

    # Partner: show top partners only (grouped), barplots of mean
    for val, title, fname in [
        ("p_bar_weighted", "Fan Share by Partner (Top grouped)", "p_partner_bar.png"),
        ("j_bar", "Judge Share by Partner (Top grouped)", "j_partner_bar.png"),
    ]:
        plt.figure(figsize=(10, 5))
        tmp = summary.groupby("partner_grouped", as_index=False)[val].mean(numeric_only=True)
        # order by count desc then mean
        order = partner_counts.head(int(args.max_partner_levels)).index.tolist() + ["Other"]
        sns.barplot(data=tmp, x="partner_grouped", y=val, order=[x for x in order if x in tmp["partner_grouped"].astype(str).tolist()])
        plt.xticks(rotation=45, ha="right")
        plt.xlabel("Partner (grouped)")
        plt.ylabel(val)
        plt.title(title)
        _savefig(out_dir / "figs" / fname)

    # 13) Export a combined wide table for writing
    combined = summary[[
        "season",
        "name",
        "p_bar_weighted",
        "j_bar",
        "ci_width_mean",
        "weeks_survived",
        "weeks_j_available",
        "celebrity_industry",
        "industry_grouped",
        "celebrity_age_during_season",
        "age_bin",
        "ballroom_partner",
        "partner_grouped",
    ]].copy()

    combined_out = out_dir / "tables" / "contestant_level_p_vs_j.csv"
    combined.to_csv(combined_out, index=False)
    print(f"Wrote: {combined_out}")


if __name__ == "__main__":
    main()
