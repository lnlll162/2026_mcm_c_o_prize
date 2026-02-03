from __future__ import annotations

import argparse
from pathlib import Path
import sys

import matplotlib
matplotlib.use("Agg")

import matplotlib.pyplot as plt
import pandas as pd
import seaborn as sns

# Ensure project root is on sys.path
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from src.data import build_alive_sets_and_elim_sets, build_season_frame, load_raw_csv
from src.model import ModelConfig, infer_fan_shares_percent


def _savefig(path: Path) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    plt.tight_layout()
    plt.savefig(path, dpi=200)
    plt.close()
    print(f"Wrote: {path}")


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--season", type=int, required=True)
    parser.add_argument("--csv", type=str, default=None)
    parser.add_argument("--out-dir", type=str, default="outputs")
    parser.add_argument("--week", type=int, default=None, help="If set, only plot this week.")

    # Use final model parameters
    parser.add_argument("--alpha", type=float, default=0.10)
    parser.add_argument("--lam", type=float, default=1.0)
    parser.add_argument("--beta", type=float, default=0.01)
    parser.add_argument("--delta", type=float, default=0.05)
    parser.add_argument("--max-iter", type=int, default=200)

    # Use final evaluation metric
    parser.add_argument("--k-extra", type=int, default=1)

    args = parser.parse_args()

    out_dir = Path(args.out_dir)

    # 1. Run inference for the season
    df = load_raw_csv(args.csv)
    season_frame, A, e = build_season_frame(df, season=args.season)
    _, E = build_alive_sets_and_elim_sets(df[df["season"] == args.season])

    cfg = ModelConfig(alpha=args.alpha, lam=args.lam, beta=args.beta, delta=args.delta, max_iter=args.max_iter)
    infer_df = infer_fan_shares_percent(season_frame, A, e, cfg)

    # 2. Choose weeks to plot
    weeks_to_plot: list[int] = []

    if args.week is not None:
        weeks_to_plot = [int(args.week)]
        print(f"Season {args.season}: Plotting specified week {weeks_to_plot[0]}.")
    else:
        # Identify controversial weeks (where prediction failed)
        controversial_weeks: list[int] = []
        for wk, df_w in infer_df.groupby("week"):
            wk = int(wk)
            E_w = [str(x) for x in (E.get(wk) or [])]
            N = len(E_w)
            if N == 0:
                continue

            pred = set(
                df_w.sort_values("C", ascending=True)["name"].astype(str).head(N + args.k_extra).tolist()
            )
            elim = set(E_w)
            inter = elim.intersection(pred)

            if len(inter) != N:  # hit_all == 0
                controversial_weeks.append(wk)

        if not controversial_weeks:
            print(f"Season {args.season}: No controversial weeks found with k_extra={args.k_extra}.")
            return

        weeks_to_plot = controversial_weeks
        print(f"Season {args.season}: Found {len(weeks_to_plot)} controversial weeks: {weeks_to_plot}")

    # 3. For each selected week, generate a plot
    for wk in weeks_to_plot:
        df_w = infer_df[infer_df["week"] == wk].copy()
        E_w = [str(x) for x in (E.get(wk) or [])]

        df_w = df_w.sort_values("p", ascending=False)
        df_w["is_eliminated"] = df_w["name"].isin(E_w)

        melted = df_w.melt(id_vars=["name", "is_eliminated"], value_vars=["j", "p"], var_name="share_type", value_name="share_value")

        sns.set_theme(style="whitegrid")
        plt.figure(figsize=(10, 6))

        # Use a palette that highlights the eliminated contestants
        palette = {True: "red", False: "grey"}

        sns.barplot(data=melted, x="name", y="share_value", hue="share_type", dodge=True)
        
        # Add red border to eliminated contestants' bars
        ax = plt.gca()
        for i, patch in enumerate(ax.patches):
            name_index = i // 2
            if name_index < len(df_w):
                is_elim = df_w.iloc[name_index]["is_eliminated"]
                if is_elim:
                    patch.set_edgecolor('red')
                    patch.set_linewidth(2)

        plt.xlabel("Contestant")
        plt.ylabel("Share")
        plt.title(f"Season {args.season}, Week {wk}: Judge vs. Fan Share (Eliminated: {', '.join(E_w)})")
        plt.xticks(rotation=45, ha="right")
        plt.legend(title="Share Type")

        _savefig(out_dir / f"case_season_{args.season}_week_{wk}.png")


if __name__ == "__main__":
    main()
