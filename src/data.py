from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
from typing import Dict, Iterable, List, Optional, Tuple

import numpy as np
import pandas as pd


@dataclass(frozen=True)
class SeasonWeekState:
    season: int
    week: int
    alive: List[str]
    eliminated: Optional[str]


def project_root() -> Path:
    return Path(__file__).resolve().parents[1]


def default_csv_path() -> Path:
    # Per your choice: root directory CSV is canonical.
    return project_root() / "2026_MCM_Problem_C_Data.csv"


def load_raw_csv(csv_path: Optional[str | Path] = None) -> pd.DataFrame:
    path = Path(csv_path) if csv_path is not None else default_csv_path()
    if not path.exists():
        raise FileNotFoundError(f"CSV not found: {path}")

    df = pd.read_csv(path)
    # Normalize column names: strip whitespace
    df.columns = [str(c).strip() for c in df.columns]
    return df


def _to_int_or_none(x) -> Optional[int]:
    if pd.isna(x):
        return None
    try:
        s = str(x).strip()
        if s == "" or s.lower() in {"na", "n/a", "nan", "none"}:
            return None
        return int(float(s))
    except Exception:
        return None


def infer_key_columns(df: pd.DataFrame) -> Tuple[str, str, str]:
    """Best-effort inference of key columns.

    Returns: (season_col, name_col, results_col)
    """
    cols = {c.lower(): c for c in df.columns}

    season_candidates = [
        "season",
        "season_number",
        "seasonnum",
    ]
    name_candidates = [
        "celebrity",
        "celebrity_name",
        "name",
        "contestant",
        "star",
    ]
    results_candidates = [
        "results",
        "result",
        "outcome",
        "placement",
        "rank",
    ]

    def pick(cands: Iterable[str]) -> Optional[str]:
        for k in cands:
            if k in cols:
                return cols[k]
        return None

    season_col = pick(season_candidates)
    name_col = pick(name_candidates)
    results_col = pick(results_candidates)

    if season_col is None:
        raise KeyError("Cannot infer season column. Please ensure a 'season' column exists.")
    if name_col is None:
        raise KeyError("Cannot infer celebrity/name column.")
    if results_col is None:
        raise KeyError("Cannot infer results column.")

    return season_col, name_col, results_col


def parse_results_to_elim_week(results_value) -> Optional[int]:
    """Parse elimination week from the 'results' field.

    We only need elimination week index for reconstructing alive sets.
    If champion/runner-up etc., return None.
    """
    if pd.isna(results_value):
        return None

    s = str(results_value).strip().lower()
    if s in {"", "na", "n/a", "none", "nan"}:
        return None

    # Common patterns: "Eliminated Week 3", "Week 3", "3", "W3"
    digits = "".join(ch if ch.isdigit() else " " for ch in s).split()
    if len(digits) == 0:
        return None

    # Heuristic: if string contains 'week' then first number is week
    if "week" in s or "wk" in s or s.startswith("w"):
        return _to_int_or_none(digits[0])

    # Pure placement like "1" or "2" likely means final placement, not elim week
    # Treat small numbers as placement and ignore.
    v = _to_int_or_none(digits[0])
    return None if v is not None and v <= 4 else v


def find_week_score_columns(df: pd.DataFrame) -> Dict[int, List[str]]:
    """Map week -> list of judge score columns for that week.

    We try to be robust to different column naming conventions.

    Heuristics:
    - Must mention a week token (e.g. 'week7', 'wk_7', 'w7').
    - Must look like a judge/points/score column.
    - Avoid confusing judge number with week number by prioritizing an explicit 'week/wk/w' token.
    """
    import re

    week_cols: Dict[int, List[str]] = {}

    def extract_week(cl: str) -> Optional[int]:
        # Prefer explicit week-like tokens
        m = re.search(r"(?:\bweek\b|\bwk\b|\bw)(?:\s|_|-)?(\d{1,2})\b", cl)
        if m:
            return _to_int_or_none(m.group(1))
        m = re.search(r"(?:week|wk|w)(\d{1,2})", cl)
        if m:
            return _to_int_or_none(m.group(1))
        return None

    def looks_like_score_col(cl: str) -> bool:
        score_tokens = [
            "score",
            "points",
            "point",
            "judge",
            "judges",
            "total",
        ]
        if not any(t in cl for t in score_tokens):
            return False
        # Exclude obvious non-score columns
        bad_tokens = [
            "rank",
            "result",
            "results",
            "elim",
            "elimin",
            "place",
            "placement",
            "vote",
            "percent",
            "share",
        ]
        return not any(t in cl for t in bad_tokens)

    for c in df.columns:
        cl = str(c).strip().lower()
        wk = extract_week(cl)
        if wk is None:
            continue
        if not looks_like_score_col(cl):
            continue
        week_cols.setdefault(wk, []).append(c)

    return dict(sorted(week_cols.items(), key=lambda kv: kv[0]))


def compute_judge_totals(df_season: pd.DataFrame, week_score_cols: Dict[int, List[str]]) -> pd.DataFrame:
    """Return DataFrame indexed by (week, name) with S_{i,w} and j_{i,w}."""
    season_col, name_col, _ = infer_key_columns(df_season)

    rows = []
    for wk, cols in week_score_cols.items():
        # Convert to numeric; N/A -> NaN
        scores = df_season[cols].apply(pd.to_numeric, errors="coerce")
        S = scores.sum(axis=1, skipna=True)
        for name, s_val in zip(df_season[name_col].astype(str).tolist(), S.tolist()):
            rows.append({"week": wk, "name": name, "S": float(s_val) if pd.notna(s_val) else np.nan})

    out = pd.DataFrame(rows)
    if out.empty:
        return out

    out["S"] = out["S"].fillna(0.0)

    # j_{i,w} will be normalized later on alive set.
    return out


def build_alive_sets_and_elims(df_season: pd.DataFrame) -> Tuple[Dict[int, List[str]], Dict[int, Optional[str]]]:
    """Reconstruct A_w and e(w) for one season.

    Strategy:
    - Use 'results' to infer elimination week for each contestant if possible.
    - Determine W as max week present in score columns.
    - A_w = contestants whose elim_week is None or elim_week >= w
    - e(w) = contestant with elim_week == w (if unique)

    Notes:
    - If multiple eliminations in a week, e(w) will be None and should be handled in loss.
    """
    season_col, name_col, results_col = infer_key_columns(df_season)
    week_score_cols = find_week_score_columns(df_season)
    if not week_score_cols:
        raise ValueError("No week score columns found (expected columns containing 'week' and 'score').")

    W = max(week_score_cols.keys())

    elim_week = {
        str(n): parse_results_to_elim_week(r)
        for n, r in zip(df_season[name_col].astype(str).tolist(), df_season[results_col].tolist())
    }

    A: Dict[int, List[str]] = {}
    e: Dict[int, Optional[str]] = {wk: None for wk in range(1, W + 1)}

    for wk in range(1, W + 1):
        alive = []
        eliminated_names = []
        for name, ew in elim_week.items():
            if ew is None:
                alive.append(name)
            else:
                if ew >= wk:
                    alive.append(name)
                if ew == wk:
                    eliminated_names.append(name)

        A[wk] = sorted(alive)
        if len(eliminated_names) == 1:
            e[wk] = eliminated_names[0]
        else:
            e[wk] = None

    return A, e


def build_alive_sets_and_elim_sets(df_season: pd.DataFrame) -> Tuple[Dict[int, List[str]], Dict[int, List[str]]]:
    """Reconstruct A_w and E_w (eliminated set for week w; possibly multiple).

    E_w may be empty if no elimination is recorded.
    """
    season_col, name_col, results_col = infer_key_columns(df_season)
    week_score_cols = find_week_score_columns(df_season)
    if not week_score_cols:
        raise ValueError("No week score columns found (expected week score columns).")

    W = max(week_score_cols.keys())

    elim_week = {
        str(n): parse_results_to_elim_week(r)
        for n, r in zip(df_season[name_col].astype(str).tolist(), df_season[results_col].tolist())
    }

    A: Dict[int, List[str]] = {}
    E: Dict[int, List[str]] = {wk: [] for wk in range(1, W + 1)}

    for wk in range(1, W + 1):
        alive = []
        eliminated_names = []
        for name, ew in elim_week.items():
            if ew is None:
                alive.append(name)
            else:
                if ew >= wk:
                    alive.append(name)
                if ew == wk:
                    eliminated_names.append(name)

        A[wk] = sorted(alive)
        E[wk] = sorted(eliminated_names)

    return A, E


def build_season_frame(df: pd.DataFrame, season: int) -> Tuple[pd.DataFrame, Dict[int, List[str]], Dict[int, Optional[str]]]:
    season_col, _, _ = infer_key_columns(df)
    df_season = df[df[season_col] == season].copy()
    if df_season.empty:
        raise ValueError(f"Season {season} not found in data.")

    week_score_cols = find_week_score_columns(df_season)
    A, e = build_alive_sets_and_elims(df_season)

    judge_long = compute_judge_totals(df_season, week_score_cols)

    # Normalize j_{i,w} on alive set for each week
    # Policy: do NOT impute j. If a week has missing judge scores (sum(S)=0), j is set to NaN and flagged.
    j_rows = []

    for wk, alive in A.items():
        wk_df = judge_long[judge_long["week"] == wk].set_index("name")
        S_alive = wk_df.reindex(alive)["S"].fillna(0.0)
        denom = float(S_alive.sum())
        j_missing = int(denom <= 0)

        if denom <= 0:
            j = pd.Series(np.nan, index=alive)
        else:
            j = S_alive / denom

        for name in alive:
            jv = float(j.loc[name]) if name in j.index and pd.notna(j.loc[name]) else np.nan
            sv = float(S_alive.loc[name]) if name in S_alive.index else 0.0
            j_rows.append({
                "season": season,
                "week": wk,
                "name": str(name),
                "S": sv,
                "j": jv,
                "j_is_missing": j_missing,
            })

    season_frame = pd.DataFrame(j_rows)
    return season_frame, A, e
