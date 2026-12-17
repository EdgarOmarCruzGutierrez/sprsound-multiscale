"""Etapa silver: tipos, categorías y duplicados. No aprende nada de los datos (eso va después de la partición)."""

from __future__ import annotations

import pandas as pd

from ..core.layers import LayerIO

SEX = {"f": "F", "female": "F", "m": "M", "male": "M"}


def clean_visits(raw: pd.DataFrame) -> pd.DataFrame:
    """Una fila por visita. Los valores imposibles no se corrigen: el contrato los manda a cuarentena."""
    df = raw.drop(columns="_source_file").drop_duplicates()
    return df.assign(
        visit_date=pd.to_datetime(df["visit_date"], format="%Y-%m-%d"),
        sex=df["sex"].str.strip().str.lower().map(SEX),
        readmitted=df["readmitted"].astype("int64"),
    )


def run() -> dict:
    io = LayerIO(__name__)
    raw = io.read_raw("clinic_visits")
    return {"raw_rows": len(raw), **io.write("silver", "clinic_visits", clean_visits(raw))}
