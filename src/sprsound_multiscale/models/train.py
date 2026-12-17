"""Línea base y modelo. Todo lo que se aprende (imputación, escala, coeficientes) sale solo de train."""

from __future__ import annotations

from sklearn.compose import ColumnTransformer
from sklearn.dummy import DummyClassifier
from sklearn.impute import SimpleImputer
from sklearn.linear_model import LogisticRegression
from sklearn.pipeline import Pipeline, make_pipeline
from sklearn.preprocessing import OneHotEncoder, StandardScaler

from ..core.layers import LayerIO
from ..core.project import seed
from ..core.runs import save_model

TARGET = "readmitted"
NUMERIC = ["age", "marker", "previous_visits", "previous_marker"]
CATEGORICAL = ["sex"]


def candidates() -> dict[str, Pipeline]:
    prepare = ColumnTransformer(
        [
            ("num", make_pipeline(SimpleImputer(strategy="median", add_indicator=True), StandardScaler()), NUMERIC),
            ("cat", OneHotEncoder(handle_unknown="ignore"), CATEGORICAL),
        ]
    )
    return {
        "prevalence": Pipeline([("model", DummyClassifier(strategy="prior"))]),
        "logistic": Pipeline([("prepare", prepare), ("model", LogisticRegression(max_iter=1000, random_state=seed()))]),
    }


def run() -> dict:
    io = LayerIO(__name__)
    table = io.read("gold", "visit_features")
    train = table[table["split"] == "train"]
    for name, model in candidates().items():
        save_model(name, model.fit(train[NUMERIC + CATEGORICAL], train[TARGET]))
    return {"train_rows": len(train), "train_patients": train["patient_id"].nunique(), "models": list(candidates())}
