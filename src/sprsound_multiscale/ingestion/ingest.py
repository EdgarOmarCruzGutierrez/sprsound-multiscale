"""Etapa bronze. DEMO SINTÉTICA: reemplaza `demo_file` por la descarga o copia de tu fuente real."""

from __future__ import annotations

import tempfile
from pathlib import Path

import numpy as np
import pandas as pd

from ..core.layers import LayerIO
from ..core.project import seed


def demo_file(folder: Path, n_patients: int = 400) -> Path:
    """Visitas de pacientes inventados, con los defectos habituales: categorías mezcladas, duplicados y valores imposibles."""
    rng = np.random.default_rng(seed())
    visits = rng.integers(1, 5, n_patients)
    patient = np.repeat(np.arange(n_patients), visits)
    severity = np.repeat(rng.normal(size=n_patients), visits)
    n = len(patient)
    marker = 5 + 1.2 * severity + rng.normal(size=n)
    age = np.repeat(rng.integers(18, 90, n_patients), visits)
    logit = -1.8 + 1.1 * severity + 0.02 * (age - 55)
    df = pd.DataFrame(
        {
            "visit_id": [f"V{i:05d}" for i in range(n)],
            "patient_id": [f"P{p:04d}" for p in patient],
            "visit_date": (pd.Timestamp("2024-01-01") + pd.to_timedelta(rng.integers(0, 700, n), unit="D")).strftime("%Y-%m-%d"),
            "age": age,
            "sex": rng.choice(["F", "M", "female", "Male "], n, p=[0.4, 0.4, 0.1, 0.1]),
            "marker": marker.round(3),
            "readmitted": (rng.random(n) < 1 / (1 + np.exp(-logit))).astype(int),
        }
    )
    df.loc[rng.choice(n, 20, replace=False), "marker"] = np.nan
    df.loc[3, "age"] = 430
    df = pd.concat([df, df.iloc[[10]]], ignore_index=True)
    path = folder / "visits.csv"
    df.to_csv(path, index=False)
    return path


def run() -> dict:
    io = LayerIO(__name__)
    with tempfile.TemporaryDirectory() as folder:
        target = io.ingest(demo_file(Path(folder)), source="clinic_visits", origin="generador demo", license="CC0", synthetic=True)
    return {"file": target.name}
