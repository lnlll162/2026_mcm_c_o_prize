from __future__ import annotations

from dataclasses import dataclass
from typing import Dict, List, Optional, Tuple

import numpy as np
import pandas as pd
from scipy.optimize import minimize
from scipy.stats import rankdata


@dataclass(frozen=True)
class ModelConfig:
    alpha: float = 0.5
    lam: float = 1.0
    beta: float = 0.01
    delta: float = 0.05
    max_iter: int = 500


def _huber(x: np.ndarray, delta: float) -> np.ndarray:
    ax = np.abs(x)
    quad = 0.5 * (x**2)
    lin = delta * (ax - 0.5 * delta)
    return np.where(ax <= delta, quad, lin)


def _softmax(z: np.ndarray) -> np.ndarray:
    z = z - np.max(z)
    ez = np.exp(z)
    return ez / np.sum(ez)


def infer_fan_shares_percent(
    season_frame: pd.DataFrame,
    alive_sets: Dict[int, List[str]],
    elims: Dict[int, Optional[str]],
    cfg: ModelConfig,
) -> pd.DataFrame:
    """Infer p_{i,w} for one season using Percent rule."""

    alpha = float(cfg.alpha)
    if not (0.0 <= alpha <= 1.0):
        raise ValueError("alpha must be in [0,1]")

    weeks = sorted(alive_sets.keys())
    wk_names: Dict[int, List[str]] = {wk: list(alive_sets[wk]) for wk in weeks}

    offsets: Dict[int, Tuple[int, int]] = {}
    cursor = 0
    for wk in weeks:
        n = len(wk_names[wk])
        offsets[wk] = (cursor, cursor + n)
        cursor += n

    def unpack(z_flat: np.ndarray) -> Dict[int, np.ndarray]:
        out: Dict[int, np.ndarray] = {}
        for wk in weeks:
            a, b = offsets[wk]
            out[wk] = _softmax(z_flat[a:b])
        return out

    j_map = {
        (int(r.week), str(r.name)): float(r.j)
        for r in season_frame.itertuples(index=False)
    }

    j_vec: Dict[int, np.ndarray] = {}
    for wk in weeks:
        j_vec[wk] = np.array([j_map.get((wk, n), 0.0) for n in wk_names[wk]], dtype=float)

    lam = float(cfg.lam)
    beta = float(cfg.beta)
    delta = float(cfg.delta)

    def objective(z_flat: np.ndarray) -> float:
        p = unpack(z_flat)
        loss = 0.0
        for wk in weeks:
            e = elims.get(wk)
            if e is None:
                continue
            names = wk_names[wk]
            if e not in names:
                continue

            idx_e = names.index(e)
            C = alpha * j_vec[wk] + (1.0 - alpha) * p[wk]
            Ce = C[idx_e]
            diff = Ce - np.delete(C, idx_e)
            loss += float(np.log1p(np.exp(diff)).sum())

        smooth = 0.0
        for w_prev, w_cur in zip(weeks[:-1], weeks[1:]):
            prev_names = wk_names[w_prev]
            cur_names = wk_names[w_cur]
            common = sorted(set(prev_names).intersection(cur_names))
            if not common:
                continue
            p_prev = np.array([p[w_prev][prev_names.index(n)] for n in common], dtype=float)
            p_cur = np.array([p[w_cur][cur_names.index(n)] for n in common], dtype=float)
            smooth += float(_huber(p_cur - p_prev, delta=delta).sum())

        center = 0.0
        for wk in weeks:
            Nw = float(len(wk_names[wk]))
            if Nw <= 0:
                continue
            u = 1.0 / Nw
            center += float(((p[wk] - u) ** 2).sum())

        return loss + lam * smooth + beta * center

    z0 = np.zeros(cursor, dtype=float)
    res = minimize(objective, z0, method="L-BFGS-B", options={"maxiter": int(cfg.max_iter)})
    p_hat = unpack(res.x)

    out_rows = []
    season_val = int(season_frame["season"].iloc[0]) if not season_frame.empty else None
    for wk in weeks:
        names = wk_names[wk]
        p_w = p_hat[wk]
        j_w = j_vec[wk]
        C_w = alpha * j_w + (1.0 - alpha) * p_w
        for name, jv, pv, cv in zip(names, j_w.tolist(), p_w.tolist(), C_w.tolist()):
            out_rows.append({
                "season": season_val,
                "week": wk,
                "name": name,
                "j": float(jv),
                "p": float(pv),
                "C": float(cv),
                "opt_success": bool(res.success),
                "opt_fun": float(res.fun),
                "opt_nit": int(getattr(res, "nit", 0)),
            })

    return pd.DataFrame(out_rows)


def infer_fan_shares_rank(
    season_frame: pd.DataFrame,
    alive_sets: Dict[int, List[str]],
    elims: Dict[int, Optional[str]],
    cfg: ModelConfig,
) -> pd.DataFrame:
    """Infer p_{i,w} for one season using Rank rule."""

    weeks = sorted(alive_sets.keys())
    wk_names: Dict[int, List[str]] = {wk: list(alive_sets[wk]) for wk in weeks}

    offsets: Dict[int, Tuple[int, int]] = {}
    cursor = 0
    for wk in weeks:
        n = len(wk_names[wk])
        offsets[wk] = (cursor, cursor + n)
        cursor += n

    def unpack(z_flat: np.ndarray) -> Dict[int, np.ndarray]:
        out: Dict[int, np.ndarray] = {}
        for wk in weeks:
            a, b = offsets[wk]
            out[wk] = _softmax(z_flat[a:b])
        return out

    j_map = { (int(r.week), str(r.name)): float(r.j) for r in season_frame.itertuples(index=False) }
    j_vec: Dict[int, np.ndarray] = { wk: np.array([j_map.get((wk, n), 0.0) for n in wk_names[wk]], dtype=float) for wk in weeks }

    # Precompute judge ranks.
    # If j contains NaNs (missing judge score), rankdata will propagate NaNs.
    # Treat missing j as the worst (largest) so ranks remain finite.
    j_rank: Dict[int, np.ndarray] = {}
    for wk in weeks:
        j_w = j_vec[wk]
        if np.isnan(j_w).any():
            finite = j_w[np.isfinite(j_w)]
            # 如果这一周所有 j 都是 NaN，就用 0 作为兜底；否则用“最大值 + 1”让缺失值排在最差。
            fill_val = (float(finite.max()) + 1.0) if finite.size > 0 else 0.0
            j_w = np.where(np.isnan(j_w), fill_val, j_w)
        j_rank[wk] = rankdata(j_w, method='min')

    lam = float(cfg.lam)
    beta = float(cfg.beta)
    delta = float(cfg.delta)

    def objective(z_flat: np.ndarray) -> float:
        p = unpack(z_flat)
        loss = 0.0
        for wk in weeks:
            e = elims.get(wk)
            if e is None:
                continue
            names = wk_names[wk]
            if e not in names:
                continue

            idx_e = names.index(e)
            p_rank = rankdata(p[wk], method='min')
            R = j_rank[wk] + p_rank
            Re = R[idx_e]
            # Eliminated person's rank R should be higher (worse) than others
            # diff = R_i - R_e
            diff = np.delete(R, idx_e) - Re
            loss += float(np.log1p(np.exp(diff)).sum())

        smooth = 0.0
        for w_prev, w_cur in zip(weeks[:-1], weeks[1:]):
            prev_names, cur_names = wk_names[w_prev], wk_names[w_cur]
            common = sorted(set(prev_names).intersection(cur_names))
            if not common:
                continue
            p_prev = np.array([p[w_prev][prev_names.index(n)] for n in common], dtype=float)
            p_cur = np.array([p[w_cur][cur_names.index(n)] for n in common], dtype=float)
            smooth += float(_huber(p_cur - p_prev, delta=delta).sum())

        center = 0.0
        for wk in weeks:
            Nw = float(len(wk_names[wk]))
            if Nw <= 0:
                continue
            u = 1.0 / Nw
            center += float(((p[wk] - u) ** 2).sum())

        return loss + lam * smooth + beta * center

    z0 = np.zeros(cursor, dtype=float)
    res = minimize(objective, z0, method="L-BFGS-B", options={"maxiter": int(cfg.max_iter)})
    p_hat = unpack(res.x)

    out_rows = []
    season_val = int(season_frame["season"].iloc[0]) if not season_frame.empty else None
    for wk in weeks:
        names = wk_names[wk]
        p_w = p_hat[wk]
        j_w = j_vec[wk]
        p_rank_w = rankdata(p_w, method='min')
        j_rank_w = j_rank[wk]
        R_w = j_rank_w + p_rank_w

        for i, name in enumerate(names):
            out_rows.append({
                "season": season_val,
                "week": wk,
                "name": name,
                "j": float(j_w[i]),
                "p": float(p_w[i]),
                "j_rank": int(j_rank_w[i]),
                "p_rank": int(p_rank_w[i]),
                "R": int(R_w[i]),
                "opt_success": bool(res.success),
            })

    return pd.DataFrame(out_rows)
