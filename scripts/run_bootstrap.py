from __future__ import annotations

import argparse
from pathlib import Path
import sys

import numpy as np
import pandas as pd
from scipy.optimize import minimize

# Ensure project root is on sys.path
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from src.data import build_alive_sets_and_elim_sets, build_season_frame, infer_key_columns, load_raw_csv
from src.model import ModelConfig

# Re-implementing parts of model.py to support bootstrap resampling of loss terms
def huber(x: np.ndarray, delta: float) -> np.ndarray:
    ax = np.abs(x)
    quad = 0.5 * (x**2)
    lin = delta * (ax - 0.5 * delta)
    return np.where(ax <= delta, quad, lin)

def softmax(z: np.ndarray) -> np.ndarray:
    z = z - np.max(z)
    ez = np.exp(z)
    return ez / np.sum(ez)


def run_bootstrap_season(
    season: int,
    df: pd.DataFrame,
    cfg: ModelConfig,
    B: int,
    seed: int,
) -> pd.DataFrame:
    """Run block bootstrap for one season and compute CI for p_hat."""

    rng = np.random.default_rng(seed)

    season_frame, A, e = build_season_frame(df, season=season)
    season_col, _, _ = infer_key_columns(df)
    df_season = df[df[season_col] == season].copy()
    _, E = build_alive_sets_and_elim_sets(df_season)

    weeks = sorted(A.keys())
    wk_names = {wk: list(A[wk]) for wk in weeks}
    j_map = {(int(r.week), str(r.name)): float(r.j) if pd.notna(r.j) else np.nan for r in season_frame.itertuples(index=False)}
    j_vec = {wk: np.array([j_map.get((wk, n), 0.0) for n in wk_names[wk]], dtype=float) for wk in weeks}

    # Weeks with elimination events are our blocks for resampling
    elim_weeks = [wk for wk, elim_set in E.items() if elim_set]
    if not elim_weeks:
        print(f"Season {season}: No elimination weeks found, skipping bootstrap.")
        return pd.DataFrame()

    # Parameter layout
    offsets: dict[int, tuple[int, int]] = {}
    cursor = 0
    for wk in weeks:
        n = len(wk_names[wk])
        offsets[wk] = (cursor, cursor + n)
        cursor += n

    def unpack(z_flat: np.ndarray) -> dict[int, np.ndarray]:
        out: dict[int, np.ndarray] = {}
        for wk in weeks:
            a, b = offsets[wk]
            out[wk] = softmax(z_flat[a:b])
        return out

    all_p_hats = []

    for b in range(B):
        # Block bootstrap: resample weeks with elimination events
        bootstrap_elim_weeks = rng.choice(elim_weeks, size=len(elim_weeks), replace=True)

        def objective(z_flat: np.ndarray) -> float:
            p = unpack(z_flat)
            loss = 0.0
            # L_elim is summed over the bootstrap sample of weeks
            for wk in bootstrap_elim_weeks:
                E_w = [str(x) for x in (E.get(wk) or [])]
                if not E_w:
                    continue
                names = wk_names[wk]
                C = cfg.alpha * j_vec[wk] + (1.0 - cfg.alpha) * p[wk]

                elim_idx = [names.index(x) for x in E_w if x in names]
                if not elim_idx:
                    continue
                non_idx = [i for i in range(len(names)) if i not in set(elim_idx)]
                if not non_idx:
                    continue

                C_elim = C[elim_idx]
                C_non = C[non_idx]
                diff = C_elim.reshape(-1, 1) - C_non.reshape(1, -1)
                loss += float(np.log1p(np.exp(diff)).sum())

            # Regularizers are always applied over the original full sequence of weeks
            smooth = 0.0
            for w_prev, w_cur in zip(weeks[:-1], weeks[1:]):
                prev_names = wk_names[w_prev]
                cur_names = wk_names[w_cur]
                common = sorted(set(prev_names).intersection(cur_names))
                if not common:
                    continue
                p_prev = np.array([p[w_prev][prev_names.index(n)] for n in common], dtype=float)
                p_cur = np.array([p[w_cur][cur_names.index(n)] for n in common], dtype=float)
                smooth += float(huber(p_cur - p_prev, delta=cfg.delta).sum())

            center = 0.0
            for wk in weeks:
                center += float((p[wk] ** 2).sum())

            return loss + cfg.lam * smooth + cfg.beta * center

        z0 = np.zeros(cursor, dtype=float)
        res = minimize(objective, z0, method="L-BFGS-B", options={"maxiter": int(cfg.max_iter)})
        p_hat = unpack(res.x)
        all_p_hats.append(p_hat)
        print(f"  ... bootstrap sample {b + 1}/{B} done.")

    # Summarize results
    rows = []
    for wk in weeks:
        names = wk_names[wk]
        # Collect all p_hat values for this week across all bootstrap runs
        p_samples = np.array([p_run[wk] for p_run in all_p_hats])

        p_mean = np.mean(p_samples, axis=0)
        p_lower = np.percentile(p_samples, 2.5, axis=0)
        p_upper = np.percentile(p_samples, 97.5, axis=0)

        for i, name in enumerate(names):
            rows.append({
                "season": season,
                "week": wk,
                "name": name,
                "p_mean": float(p_mean[i]),
                "p_lower_95ci": float(p_lower[i]),
                "p_upper_95ci": float(p_upper[i]),
                "ci_width": float(p_upper[i] - p_lower[i]),
            })

    return pd.DataFrame(rows)


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--season", type=int, required=True)
    parser.add_argument("--B", type=int, default=100, help="Number of bootstrap samples.")
    parser.add_argument("--seed", type=int, default=2026)
    parser.add_argument("--csv", type=str, default=None)
    parser.add_argument("--out", type=str, default=None, help="Output path. Default: outputs/bootstrap_season_{season}.csv")

    # Model config
    parser.add_argument("--alpha", type=float, default=0.10)
    parser.add_argument("--lam", type=float, default=1.0)
    parser.add_argument("--beta", type=float, default=0.01)
    parser.add_argument("--delta", type=float, default=0.05)
    parser.add_argument("--max-iter", type=int, default=150)

    args = parser.parse_args()

    cfg = ModelConfig(
        alpha=float(args.alpha),
        lam=float(args.lam),
        beta=float(args.beta),
        delta=float(args.delta),
        max_iter=int(args.max_iter),
    )

    df = load_raw_csv(args.csv)

    print(f"Running bootstrap for season {args.season} (B={args.B})...")
    results = run_bootstrap_season(args.season, df, cfg, B=int(args.B), seed=int(args.seed))

    if not results.empty:
        out_path = Path(args.out) if args.out else Path("outputs") / f"bootstrap_season_{args.season}.csv"
        out_path.parent.mkdir(parents=True, exist_ok=True)
        results.to_csv(out_path, index=False)
        print(f"Wrote: {out_path}")


if __name__ == "__main__":
    main()
