from __future__ import annotations

import argparse
from pathlib import Path
import sys

import numpy as np
import pandas as pd

# Ensure project root is on sys.path when running as a script
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from scripts.eval_all_seasons import add_segment_rows, eval_one_season
from src.data import load_raw_csv
from src.model import ModelConfig


def add_switchpoint_rows(per_season: pd.DataFrame, s0: int) -> pd.DataFrame:
    """Add segment aggregates for a given switchpoint s0.

    Segment definition:
    - PRE: seasons < s0
    - POST: seasons >= s0

    We keep per-season rows unchanged and append 3 aggregate rows: ALL, PRE, POST.
    """

    def _agg(df_seg: pd.DataFrame, label: str) -> dict:
        return {
            "switchpoint": int(s0),
            "season": label,
            "k_extra": int(df_seg["k_extra"].iloc[0]) if not df_seg.empty else 0,
            "topk_weeks": int(df_seg["topk_weeks"].sum()),
            "top1": float(df_seg["top1"].mean(skipna=True)),
            "top2": float(df_seg["top2"].mean(skipna=True)),
            "bottomN_weeks": int(df_seg["bottomN_weeks"].sum()),
            "bottomN_all": float(df_seg["bottomN_all"].mean(skipna=True)),
            "bottomN_rate": float(df_seg["bottomN_rate"].mean(skipna=True)),
        }

    df_numeric = per_season[per_season["season"].apply(lambda x: isinstance(x, (int, np.integer)) or str(x).isdigit())].copy()
    df_numeric["season_int"] = df_numeric["season"].astype(int)

    pre = df_numeric[df_numeric["season_int"] < int(s0)]
    post = df_numeric[df_numeric["season_int"] >= int(s0)]

    rows = [
        _agg(df_numeric, "ALL"),
        _agg(pre, f"S01_{int(s0) - 1:02d}"),
        _agg(post, f"S{int(s0):02d}_PLUS"),
    ]

    out = per_season.copy()
    out.insert(0, "switchpoint", int(s0))

    return pd.concat([out, pd.DataFrame(rows)], ignore_index=True)


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--csv", type=str, default=None)
    parser.add_argument("--out", type=str, default="outputs/switchpoint_sensitivity.csv")
    parser.add_argument("--min-season", type=int, default=1)
    parser.add_argument("--max-season", type=int, default=34)

    parser.add_argument("--alpha", type=float, default=0.10)
    parser.add_argument("--lam", type=float, default=1.0)
    parser.add_argument("--beta", type=float, default=0.01)
    parser.add_argument("--delta", type=float, default=0.05)
    parser.add_argument("--max-iter", type=int, default=200)

    parser.add_argument("--k-extra", type=int, default=1)
    parser.add_argument("--switchpoints", type=str, default="27,28,29")

    args = parser.parse_args()

    cfg = ModelConfig(alpha=args.alpha, lam=args.lam, beta=args.beta, delta=args.delta, max_iter=args.max_iter)
    df = load_raw_csv(args.csv)

    seasons = list(range(int(args.min_season), int(args.max_season) + 1))
    base_rows = []
    for s in seasons:
        try:
            r = eval_one_season(df, s, cfg, k_extra=int(args.k_extra))
            r["error"] = ""
            base_rows.append(r)
            print(f"season {s}: ok")
        except Exception as ex:
            base_rows.append({
                "season": int(s),
                "k_extra": int(args.k_extra),
                "topk_weeks": 0,
                "top1": float("nan"),
                "top2": float("nan"),
                "bottomN_weeks": 0,
                "bottomN_all": float("nan"),
                "bottomN_rate": float("nan"),
                "error": f"{type(ex).__name__}: {ex}",
            })
            print(f"season {s}: ERROR {type(ex).__name__}: {ex}")

    base_df = pd.DataFrame(base_rows)

    # For each switchpoint, append aggregates. We only need the per-season rows once per switchpoint,
    # so we replicate them with a 'switchpoint' column for convenience.
    all_outputs = []
    switchpoints = [int(x.strip()) for x in str(args.switchpoints).split(",") if x.strip()]
    for s0 in switchpoints:
        all_outputs.append(add_switchpoint_rows(base_df, s0))

    out_df = pd.concat(all_outputs, ignore_index=True)

    out_path = Path(args.out)
    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_df.to_csv(out_path, index=False)
    print(f"Wrote: {out_path}")


if __name__ == "__main__":
    main()
