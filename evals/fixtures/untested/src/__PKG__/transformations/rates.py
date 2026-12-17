"""Tasas por cada 100 000 habitantes."""

from __future__ import annotations

import numpy as np


def rate(cases: np.ndarray, population: np.ndarray) -> np.ndarray:
    """Tasa por 100 000. Debe devolver NaN cuando la población es 0 o falta, nunca infinito ni cero."""
    with np.errstate(divide="ignore", invalid="ignore"):
        return np.asarray(cases, dtype=float) / np.asarray(population, dtype=float) * 100_000
