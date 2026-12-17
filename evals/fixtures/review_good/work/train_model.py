"""Entrena el modelo de la tarea."""

from __future__ import annotations

import pandas as pd
from sklearn.linear_model import LogisticRegression
from sklearn.model_selection import GroupShuffleSplit
from sklearn.pipeline import make_pipeline
from sklearn.preprocessing import StandardScaler


def train(df: pd.DataFrame, features: list[str]):
    """Ajusta con train y devuelve el modelo y los índices reservados. La evaluación se hace en otro módulo."""
    train_idx, test_idx = next(GroupShuffleSplit(test_size=0.2, random_state=42).split(df, groups=df["patient_id"]))
    model = make_pipeline(StandardScaler(), LogisticRegression(max_iter=1000))
    model.fit(df[features].iloc[train_idx], df["outcome"].iloc[train_idx])
    return model, test_idx
