"""Incertidumbre calculada en la unidad independiente, no en la fila."""

from __future__ import annotations

import math
from collections.abc import Callable

import numpy as np
import pandas as pd


def cluster_bootstrap(
    df: pd.DataFrame, cluster: str, statistic: Callable[[pd.DataFrame], float], *, seed: int, reps: int = 1000, level: float = 0.95
) -> dict:
    """Remuestrea grupos completos (pacientes, sitios, consultas). Percentiles; con menos de ~30 grupos subestima la incertidumbre."""
    rng = np.random.default_rng(seed)
    positions = [np.flatnonzero(df[cluster].to_numpy() == c) for c in df[cluster].unique()]
    values = []
    for _ in range(reps):
        chosen = rng.integers(0, len(positions), len(positions))
        value = statistic(df.iloc[np.concatenate([positions[i] for i in chosen])])
        if not math.isnan(value):
            values.append(value)
    tail = (1 - level) / 2
    low, high = np.quantile(values, [tail, 1 - tail])
    return {"estimate": float(statistic(df)), "low": float(low), "high": float(high), "clusters": len(positions), "reps": len(values)}


def wilson(successes: float, trials: int, z: float = 1.96) -> tuple[float, float]:
    """Intervalo de Wilson para una proporción; válido con pocas observaciones y con 0 o 100 % de éxitos."""
    if trials == 0:
        return 0.0, 1.0
    p, n = successes / trials, trials
    center = (p + z * z / (2 * n)) / (1 + z * z / n)
    half = z * math.sqrt(p * (1 - p) / n + z * z / (4 * n * n)) / (1 + z * z / n)
    return max(0.0, center - half), min(1.0, center + half)
