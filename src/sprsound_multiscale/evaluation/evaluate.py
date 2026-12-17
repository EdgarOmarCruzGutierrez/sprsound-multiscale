"""Evaluación. `run` usa validation; `run_final` abre test una sola vez, con el modelo ya elegido."""

from __future__ import annotations

import pandas as pd
from sklearn.metrics import brier_score_loss, roc_auc_score

from ..core.holdout import open_holdout
from ..core.layers import LayerIO
from ..core.project import seed
from ..core.runs import load_model, write_metrics
from ..core.stats import cluster_bootstrap

TARGET, UNIT = "readmitted", "patient_id"
MODELS = ("prevalence", "logistic")


def auc(df: pd.DataFrame) -> float:
    return roc_auc_score(df[TARGET], df["score"]) if df[TARGET].nunique() == 2 else float("nan")


def score(table: pd.DataFrame) -> dict:
    """Intervalos por paciente: sus visitas no son observaciones independientes."""
    result = {"rows": len(table), "patients": table[UNIT].nunique(), "event_rate": table[TARGET].mean()}
    for name in MODELS:
        model = load_model(name)
        scored = table.assign(score=model.predict_proba(table)[:, 1])
        result[name] = {
            "roc_auc": cluster_bootstrap(scored, UNIT, auc, seed=seed(), reps=500),
            "brier": cluster_bootstrap(scored, UNIT, lambda d: brier_score_loss(d[TARGET], d["score"]), seed=seed(), reps=500),
        }
    return result


def run() -> dict:
    io = LayerIO(__name__)
    table = io.read("gold", "visit_features")
    return write_metrics("validation", score(table[table["split"] == "validation"]))["metrics"]


def run_final(reason: str) -> dict:
    return write_metrics("final", score(open_holdout("visit_features", reason)))["metrics"]
