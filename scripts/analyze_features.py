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
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from src.data import infer_key_columns, load_raw_csv


def _savefig(path: Path) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    plt.tight_layout()
    plt.savefig(path, dpi=200)
    plt.close()
    print(f"Wrote: {path}")


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--bootstrap-dir", type=str, default="outputs", help="Directory with bootstrap_season_*.csv files")
    parser.add_argument("--raw-data", type=str, default=None, help="Path to original data CSV")
    parser.add_argument("--out-dir", type=str, default="outputs")
    parser.add_argument("--min-industry-size", type=int, default=5, help="Merge industries with fewer contestants than this")
    args = parser.parse_args()

    out_dir = Path(args.out_dir)

    # 1. Load all bootstrap results
    bs_files = list(Path(args.bootstrap_dir).glob("bootstrap_season_*.csv"))
    if not bs_files:
        print(f"Error: No bootstrap files found in {args.bootstrap_dir}. Please run scripts/run_bootstrap.py first.")
        sys.exit(1)

    bs_df = pd.concat([pd.read_csv(f) for f in bs_files], ignore_index=True)

    # 2. Load raw data for static features
    raw_df = load_raw_csv(args.raw_data)
    season_col, name_col, _ = infer_key_columns(raw_df)
    static_features = raw_df[[season_col, name_col, "celebrity_industry", "celebrity_age_during_season"]].drop_duplicates()
    static_features.rename(columns={season_col: "season", name_col: "name"}, inplace=True)

    # 3. Merge bootstrap results with static features
    df = pd.merge(bs_df, static_features, on=["season", "name"], how="left")

    # 4. Calculate weighted season-average p_hat for each contestant
    # Weight by inverse CI width: more certain estimates get higher weight
    # Add a small epsilon to avoid division by zero
    df["weight"] = 1.0 / (df["ci_width"] + 1e-6)

    def weighted_avg(g: pd.DataFrame, col: str) -> float:
        return float(np.average(g[col], weights=g["weight"])) if not g.empty else float("nan")

    summary = df.groupby(["season", "name"], as_index=False).apply(
        lambda g: pd.Series({
            "p_bar_weighted": weighted_avg(g, "p_mean"),
            "ci_width_mean": g["ci_width"].mean(),
            "weeks_survived": len(g),
        })
    )

    # Merge static features back into summary
    summary = pd.merge(summary, static_features, on=["season", "name"], how="left")

    # 5. Pre-process industry: merge small categories
    counts = summary["celebrity_industry"].value_counts()
    small = counts[counts < args.min_industry_size].index
    summary["industry_grouped"] = summary["celebrity_industry"].replace(small, "Other")

    # 6. Group-by analysis for industry
    industry_summary = summary.groupby("industry_grouped")["p_bar_weighted"].agg(["mean", "std", "count"]).sort_values("mean", ascending=False)
    industry_out = out_dir / "feature_analysis_industry.csv"
    industry_summary.to_csv(industry_out)
    print(f"Wrote: {industry_out}")

    # 6b. Significance test for industry (non-parametric due to non-normality / unequal sizes)
    industry_groups = [g["p_bar_weighted"].dropna().to_numpy() for _, g in summary.groupby("industry_grouped") if len(g) >= 2]
    if len(industry_groups) >= 2:
        kw_industry = stats.kruskal(*industry_groups)
        industry_p = float(kw_industry.pvalue)
        industry_stat = float(kw_industry.statistic)
    else:
        industry_p = float("nan")
        industry_stat = float("nan")


    # 7. Plot industry comparison
    sns.set_theme(style="whitegrid")
    plt.figure(figsize=(10, 6))
    order = industry_summary.index
    sns.boxplot(data=summary, x="p_bar_weighted", y="industry_grouped", order=order)
    plt.xlabel("Weighted Average Fan Share (p_bar)")
    plt.ylabel("Celebrity Industry")
    plt.title("Fan Share by Celebrity Industry")
    _savefig(out_dir / "fig_feature_industry_boxplot.png")

    # 8. Bin age and do group-by analysis
    summary["age_bin"] = pd.cut(summary["celebrity_age_during_season"], bins=[0, 20, 30, 40, 50, 100], labels=["<20", "20-30", "30-40", "40-50", "50+"])
    age_summary = summary.groupby("age_bin")["p_bar_weighted"].agg(["mean", "std", "count"])
    age_out = out_dir / "feature_analysis_age.csv"
    age_summary.to_csv(age_out)
    print(f"Wrote: {age_out}")

    # 8b. Significance tests for age bins
    age_groups = [g["p_bar_weighted"].dropna().to_numpy() for _, g in summary.groupby("age_bin") if len(g) >= 2]
    if len(age_groups) >= 2:
        kw_age = stats.kruskal(*age_groups)
        age_p_kw = float(kw_age.pvalue)
        age_stat_kw = float(kw_age.statistic)
    else:
        age_p_kw = float("nan")
        age_stat_kw = float("nan")

    # One-way ANOVA as a parametric reference (may be sensitive to non-normality)
    if len(age_groups) >= 2:
        f_age = stats.f_oneway(*age_groups)
        age_p_anova = float(f_age.pvalue)
        age_stat_anova = float(f_age.statistic)
    else:
        age_p_anova = float("nan")
        age_stat_anova = float("nan")

    # 9. Write significance summary
    sig_rows = [
        {
            "feature": "age_bin",
            "test": "kruskal",
            "statistic": age_stat_kw,
            "p_value": age_p_kw,
            "groups": int(len(age_groups)),
        },
        {
            "feature": "age_bin",
            "test": "anova",
            "statistic": age_stat_anova,
            "p_value": age_p_anova,
            "groups": int(len(age_groups)),
        },
        {
            "feature": "industry_grouped",
            "test": "kruskal",
            "statistic": industry_stat,
            "p_value": industry_p,
            "groups": int(len(industry_groups)),
        },
    ]

    sig_out = out_dir / "feature_significance_tests.csv"
    pd.DataFrame(sig_rows).to_csv(sig_out, index=False)
    print(f"Wrote: {sig_out}")

    # 9. Plot age comparison
    plt.figure(figsize=(8, 5))
    sns.barplot(data=age_summary.reset_index(), x="age_bin", y="mean")
    plt.xlabel("Age Group")
    plt.ylabel("Mean Weighted Average Fan Share (p_bar)")
    plt.title("Fan Share by Celebrity Age")
    _savefig(out_dir / "fig_feature_age_barplot.png")


if __name__ == "__main__":
    main()
