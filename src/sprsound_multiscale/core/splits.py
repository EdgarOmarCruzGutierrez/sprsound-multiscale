"""Particiones sin fuga. La asignación se guarda en gold (columna `split`): train, validation o test."""

from __future__ import annotations

import hashlib

import numpy as np
import pandas as pd


def group_split(groups: pd.Series, *, validation: float, test: float, salt: str) -> pd.Series:
    """Asigna cada grupo completo a una partición según el hash de su clave.

    No depende del orden ni de qué otros grupos existan: agregar pacientes nuevos no mueve a los anteriores.
    """

    def position(value) -> float:
        return int(hashlib.sha256(f"{salt}|{value}".encode()).hexdigest()[:12], 16) / 16**12

    where = groups.map({g: position(g) for g in groups.unique()})
    return pd.Series(np.select([where < test, where < test + validation], ["test", "validation"], "train"), index=groups.index)


def temporal_split(times: pd.Series, *, validation_from, test_from) -> pd.Series:
    """Todo lo de test es posterior a validation, y todo lo de validation es posterior a train."""
    validation_from, test_from = pd.Timestamp(validation_from), pd.Timestamp(test_from)
    if validation_from >= test_from:
        raise ValueError("validation_from debe ser anterior a test_from")
    return pd.Series(np.select([times >= test_from, times >= validation_from], ["test", "validation"], "train"), index=times.index)


def assert_disjoint(df: pd.DataFrame, key: str, split: str = "split") -> None:
    """Falla si una misma entidad aparece en más de una partición."""
    shared = df.groupby(key)[split].nunique()
    if (shared > 1).any():
        raise ValueError(f"fuga: {int((shared > 1).sum())} valores de '{key}' aparecen en más de una partición")
