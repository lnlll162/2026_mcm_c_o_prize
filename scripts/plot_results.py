from __future__ import annotations

import argparse
from pathlib import Path

import matplotlib
matplotlib.use("Agg")

import matplotlib.pyplot as plt
import pandas as pd
import seaborn as sns


def _savefig(path: Path) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    plt.tight_layout()
    plt.savefig(path, dpi=200)
    plt.close()


def plot_alpha_curve_k1(df: pd.DataFrame, out_path: Path) -> None:
    # Expect k_extra column exists; filter to k=1
    if "k_extra" in df.columns:
        df = df[df["k_extra"] == 1].copy()

    df = df.sort_values("alpha")

    sns.set_theme(style="whitegrid")
    fig = plt.figure(figsize=(8, 4.5))

    plt.plot(df["alpha"], df["ALL_bottomN_all"], label="ALL bottomN_all", linewidth=2)
    plt.plot(df["alpha"], df["ALL_bottomN_rate"], label="ALL bottomN_rate", linewidth=2)

    plt.xlabel("alpha")
    plt.ylabel("score")
    plt.title("Alpha sensitivity (k=1, bottom-(N+1))")
    plt.legend(loc="best")

    _savefig(out_path)


def plot_segment_compare_k1(df: pd.DataFrame, out_path: Path) -> None:
    if "k_extra" in df.columns:
        df = df[df["k_extra"] == 1].copy()

    df = df.sort_values("alpha")

    sns.set_theme(style="whitegrid")
    plt.figure(figsize=(8, 4.5))

    plt.plot(df["alpha"], df["S01_27_bottomN_all"], label="S01_27 bottomN_all", linewidth=2)
    plt.plot(df["alpha"], df["S28_PLUS_bottomN_all"], label="S28_PLUS bottomN_all", linewidth=2)

    plt.xlabel("alpha")
    plt.ylabel("bottomN_all")
    plt.title("Segment comparison (k=1, bottom-(N+1))")
    plt.legend(loc="best")

    _savefig(out_path)


def plot_k_compare(df_k0: pd.DataFrame, df_k1: pd.DataFrame, df_k2: pd.DataFrame, out_path: Path) -> None:
    # Use ALL_bottomN_all curves
    def prep(df: pd.DataFrame, k: int) -> pd.DataFrame:
        if "k_extra" in df.columns:
            df = df[df["k_extra"] == k].copy()
        df = df.sort_values("alpha")
        df = df[["alpha", "ALL_bottomN_all"]].copy()
        df["k_extra"] = k
        return df

    comb = pd.concat([prep(df_k0, 0), prep(df_k1, 1), prep(df_k2, 2)], ignore_index=True)

    sns.set_theme(style="whitegrid")
    plt.figure(figsize=(8, 4.5))

    for k, g in comb.groupby("k_extra"):
        plt.plot(g["alpha"], g["ALL_bottomN_all"], label=f"k={k}", linewidth=2)

    plt.xlabel("alpha")
    plt.ylabel("ALL bottomN_all")
    plt.title("k comparison: bottom-(N+k) coverage")
    plt.legend(loc="best")

    _savefig(out_path)


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--alpha-metrics-k1", type=str, default="outputs/alpha_posthoc_metrics.csv")
    parser.add_argument("--alpha-metrics-k0", type=str, default=None)
    parser.add_argument("--alpha-metrics-k2", type=str, default=None)
    parser.add_argument("--out-dir", type=str, default="outputs")
    args = parser.parse_args()

    out_dir = Path(args.out_dir)

    df_k1 = pd.read_csv(args.alpha_metrics_k1)

    plot_alpha_curve_k1(df_k1, out_dir / "fig_alpha_curve_k1.png")
    plot_segment_compare_k1(df_k1, out_dir / "fig_segment_compare_k1.png")

    # Optional k=0/2 compare if provided
    if args.alpha_metrics_k0 and args.alpha_metrics_k2:
        df_k0 = pd.read_csv(args.alpha_metrics_k0)
        df_k2 = pd.read_csv(args.alpha_metrics_k2)
        plot_k_compare(df_k0, df_k1, df_k2, out_dir / "fig_k_compare.png")


if __name__ == "__main__":
    main()
