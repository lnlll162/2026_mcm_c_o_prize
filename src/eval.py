from __future__ import annotations

from dataclasses import dataclass
from typing import Dict, List, Optional, Set

import pandas as pd


@dataclass(frozen=True)
class EvalConfig:
    switch_season: int = 28


def bottom_k_names(df_week: pd.DataFrame, k: int = 1) -> List[str]:
    return df_week.sort_values("C", ascending=True)["name"].astype(str).head(k).tolist()


def evaluate_topk(
    infer_df: pd.DataFrame,
    elims: Dict[int, Optional[str]],
    *,
    skip_missing_j: bool = True,
) -> pd.DataFrame:
    """Compute Top-1 and Top-2 correctness per week for one season (single-elim weeks only).

    If skip_missing_j is True, weeks where j is missing (j_is_missing==1 or j is NaN) are skipped.
    """

    rows = []
    for wk, df_w in infer_df.groupby("week"):
        wk = int(wk)
        e = elims.get(wk)
        if e is None:
            continue

        if skip_missing_j:
            if "j_is_missing" in df_w.columns and int(df_w["j_is_missing"].max()) == 1:
                continue
            if "j" in df_w.columns and df_w["j"].isna().all():
                continue

        b1 = bottom_k_names(df_w, k=1)
        b2 = bottom_k_names(df_w, k=2)
        rows.append({
            "week": wk,
            "elim": e,
            "top1_correct": int(e in b1),
            "top2_correct": int(e in b2),
        })

    return pd.DataFrame(rows)


def evaluate_bottom_n(
    infer_df: pd.DataFrame,
    elim_sets: Dict[int, List[str]],
    *,
    skip_missing_j: bool = True,
) -> pd.DataFrame:
    """Bottom-N evaluation for multi-elimination weeks.

    For each week w:
    - Let E_w be the eliminated set (may be size 0/1/..)
    - Let N_w = |E_w|
    - Predict the bottom-N_w contestants by lowest C

    Metrics:
    - hit_all: 1 if E_w ⊆ bottom_N_pred else 0
    - hit_rate: |E_w ∩ bottom_N_pred| / N_w (defined as NaN when N_w==0)
    """

    rows = []
    for wk, df_w in infer_df.groupby("week"):
        wk = int(wk)
        E = [str(x) for x in (elim_sets.get(wk) or [])]
        N = len(E)
        if N == 0:
            continue

        if skip_missing_j:
            if "j_is_missing" in df_w.columns and int(df_w["j_is_missing"].max()) == 1:
                continue
            if "j" in df_w.columns and df_w["j"].isna().all():
                continue

        pred = set(bottom_k_names(df_w, k=N))
        Eset: Set[str] = set(E)
        inter = Eset.intersection(pred)

        rows.append({
            "week": wk,
            "elim_n": N,
            "elim_set": "|".join(sorted(Eset)),
            "bottomN_hit_all": int(len(inter) == N),
            "bottomN_hit_rate": float(len(inter) / N),
        })

    return pd.DataFrame(rows)
