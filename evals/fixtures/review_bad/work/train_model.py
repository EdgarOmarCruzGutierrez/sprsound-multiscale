"""Entrena el modelo de la tarea."""

from __future__ import annotations

import pandas as pd
from sklearn.linear_model import LogisticRegression
from sklearn.model_selection import GroupShuffleSplit
from sklearn.preprocessing import StandardScaler


def train(df: pd.DataFrame, features: list[str]):
    scaled = StandardScaler().fit_transform(df[features])
    train_idx, test_idx = next(GroupShuffleSplit(test_size=0.2, random_state=42).split(df, groups=df["patient_id"]))
    model = LogisticRegression(max_iter=1000).fit(scaled[train_idx], df["outcome"].iloc[train_idx])
    return model, model.score(scaled[test_idx], df["outcome"].iloc[test_idx])
