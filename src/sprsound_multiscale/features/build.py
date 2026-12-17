"""Etapa gold: variables disponibles al momento de predecir y partición por paciente."""

from __future__ import annotations

import pandas as pd

from ..core.layers import LayerIO
from ..core.splits import assert_disjoint, group_split


def build_features(visits: pd.DataFrame) -> pd.DataFrame:
    """Solo usa información de la visita y de visitas ANTERIORES del mismo paciente."""
    df = visits.sort_values(["patient_id", "visit_date", "visit_id"]).reset_index(drop=True)
    by_patient = df.groupby("patient_id")
    df["previous_visits"] = by_patient.cumcount().astype("int64")
    df["previous_marker"] = by_patient["marker"].shift(1)
    df["split"] = group_split(df["patient_id"], validation=0.2, test=0.2, salt="v1")
    assert_disjoint(df, "patient_id")
    return df[["visit_id", "patient_id", "visit_date", "age", "sex", "marker", "previous_visits", "previous_marker", "readmitted", "split"]]


def run() -> dict:
    io = LayerIO(__name__)
    return io.write("gold", "visit_features", build_features(io.read("silver", "clinic_visits")))
