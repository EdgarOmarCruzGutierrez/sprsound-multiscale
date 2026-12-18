"""Prueba del caso completo y de sus fugas típicas, en una carpeta temporal."""

import pandas as pd
import pytest

from sprsound_multiscale import pipeline
from sprsound_multiscale.features.build import build_features
from sprsound_multiscale.ingestion.ingest import SourceError
from sprsound_multiscale.transformations.build import clean_visits

# Fallo esperado y acotado: config/sources.toml está en mode = "sprsound" (SPR-003), pero
# transformations y features siguen siendo los de la demo. SPR-004 debe sustituir estas dos
# pruebas por una de extremo a extremo con una miniatura de BioCAS2022 y quitar esta marca.
DEMO_RETIRADA = pytest.mark.xfail(
    strict=True,
    raises=SourceError,
    reason="Pipeline de la demo retirado al ingerir SPRSound (SPR-003); se sustituye en SPR-004",
)


@DEMO_RETIRADA
def test_pipeline_end_to_end(sandbox):
    results = pipeline.run()
    silver = results["transform"]
    assert silver["raw_rows"] == silver["rows_in"] + 1  # el duplicado exacto
    assert silver["rows_quarantined"] == 1  # la edad de 430 años
    metrics = results["evaluate"]
    assert metrics["logistic"]["roc_auc"]["low"] > metrics["prevalence"]["roc_auc"]["estimate"]


@DEMO_RETIRADA
def test_final_uses_unseen_patients(approved):
    pipeline.run()
    seen = set(pd.read_parquet(approved / "data/03_gold/visit_features.parquet")["patient_id"])
    held = set(pd.read_parquet(approved / "data/03_gold/_holdout/visit_features.parquet")["patient_id"])
    assert held and not seen & held
    assert pipeline.final("prueba")["patients"] == len(held)


def test_features_do_not_use_the_future():
    visits = pd.DataFrame(
        {
            "visit_id": ["a", "b", "c"],
            "patient_id": ["p", "p", "p"],
            "visit_date": pd.to_datetime(["2024-03-01", "2024-01-01", "2024-02-01"]),
            "age": 50,
            "sex": "F",
            "marker": [3.0, 1.0, 2.0],
            "readmitted": 0,
        }
    )
    features = build_features(visits).set_index("visit_id")
    assert pd.isna(features.loc["b", "previous_marker"])
    assert features.loc["c", "previous_marker"] == 1.0
    assert features.loc["a", "previous_marker"] == 2.0


def test_unknown_category_is_not_guessed():
    raw = pd.DataFrame({"visit_date": ["2024-01-01"], "sex": ["desconocido"], "readmitted": [0], "_source_file": ["x"]})
    assert clean_visits(raw)["sex"].isna().all()
