from __future__ import annotations

import argparse
from pathlib import Path
import sys

import pandas as pd

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from src.data import build_season_frame, load_raw_csv, find_week_score_columns, infer_key_columns


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--season", type=int, required=True)
    parser.add_argument("--csv", type=str, default=None)
    parser.add_argument("--show-cols", action="store_true")
    args = parser.parse_args()

    df = load_raw_csv(args.csv)
    season_col, name_col, _ = infer_key_columns(df)
    df_season = df[df[season_col] == args.season].copy()

    wk_cols = find_week_score_columns(df_season)
    print(f"=== Inspect season {args.season} ===")
    print(f"Contestants: {df_season[name_col].nunique()}  Rows: {len(df_season)}")
    print(f"Detected weeks: {list(wk_cols.keys())[:10]}{'...' if len(wk_cols)>10 else ''} (count={len(wk_cols)})")

    season_frame, A, e = build_season_frame(df, season=args.season)

    for wk in sorted(A.keys()):
        alive = A[wk]
        elim = e.get(wk)
        wk_df = season_frame[season_frame["week"] == wk]
        s_sum = float(wk_df["S"].sum()) if not wk_df.empty else 0.0
        j_sum = float(wk_df["j"].sum()) if not wk_df.empty else 0.0
        j_max_row = wk_df.sort_values("j", ascending=False).head(1)
        j_max_name = j_max_row["name"].iloc[0] if not j_max_row.empty else None
        j_max_val = float(j_max_row["j"].iloc[0]) if not j_max_row.empty else None

        print(f"\n-- Week {wk} --")
        print(f"  |A_w|={len(alive)}  e(w)={elim if elim is not None else 'None'}")
        print(f"  sum(S)={s_sum:.6f}  sum(j)={j_sum:.6f}")
        if j_max_name is not None:
            print(f"  max(j)={j_max_val:.3f} by {j_max_name}")

        if args.show_cols:
            cols = wk_cols.get(wk, [])
            print(f"  score_cols({len(cols)}): {cols}")

        if s_sum <= 0:
            cols = wk_cols.get(wk, [])
            if cols:
                scores = df_season[cols].apply(pd.to_numeric, errors="coerce")
                row_sums = scores.sum(axis=1, skipna=True)
                na_rate = float(scores.isna().mean().mean()) if scores.size else 0.0
                print(f"  DIAG: week score cols found but sum(S)=0. NA-rate={na_rate:.3f} row_sum_nonzero={int((row_sums>0).sum())}/{len(row_sums)}")
            else:
                print("  DIAG: no score columns matched for this week")


if __name__ == "__main__":
    main()
