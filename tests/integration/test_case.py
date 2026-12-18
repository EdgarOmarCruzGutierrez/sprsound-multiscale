"""Prueba del caso completo y de sus fugas típicas, en una carpeta temporal.

Extremo a extremo (SPR-004): ingesta + silver con una miniatura inventada de BioCAS2022. Las etapas features, train y
evaluate siguen siendo las de la demo hasta SPR-009; por eso el recorrido llega hasta silver.
"""

import json
import wave

import numpy as np
import pandas as pd

from sprsound_multiscale import pipeline
from sprsound_multiscale.core.layers import manifest
from sprsound_multiscale.features.build import build_features
from sprsound_multiscale.ingestion import ingest as ing

# (carpeta del JSON, carpeta del WAV, nombre) -> (etiqueta, eventos (start, end, type))
MINIATURA = {
    ("train2022_json", "train2022_wav", "30000001_2.0_0_p1_1"): ("Normal", [("0", "120", "Normal"), ("200", "260", "Wheeze")]),
    ("train2022_json", "train2022_wav", "30000002_9.5_1_p3_2"): ("DAS", [("30", "90", "Fine Crackle")]),
    ("test2022_json/inter_test_json", "test2022_wav", "40000001_4.0_1_p2_3"): ("CAS & DAS", [("0", "300", "Wheeze+Crackle")]),
    ("test2022_json/intra_test_json", "test2022_wav", "30000001_2.0_0_p4_4"): ("Poor Quality", [("10", "50", "Stridor")]),
}


def miniatura(base):
    for (carpeta_json, carpeta_wav, nombre), (etiqueta, eventos) in MINIATURA.items():
        js, wv = base / "BioCAS2022" / carpeta_json, base / "BioCAS2022" / carpeta_wav
        js.mkdir(parents=True, exist_ok=True)
        wv.mkdir(parents=True, exist_ok=True)
        contenido = {"record_annotation": etiqueta, "event_annotation": [{"start": s, "end": e, "type": t} for s, e, t in eventos]}
        (js / f"{nombre}.json").write_text(json.dumps(contenido), encoding="utf-8")
        with wave.open(str(wv / f"{nombre}.wav"), "wb") as w:
            w.setnchannels(1)
            w.setsampwidth(2)
            w.setframerate(8000)
            w.writeframes((np.arange(3200) % 11 * 300).astype("<i2").tobytes())
    for nombre in ("LICENSE", "README.md", "BioCAS2022/README.md"):
        (base / nombre).write_text("documentación", encoding="utf-8")
    archivos = [p for p in base.rglob("*") if p.is_file()]
    arbol = {
        "truncated": False,
        "tree": [{"path": p.relative_to(base).as_posix(), "type": "blob", "sha": ing.git_blob_sha1(p)} for p in archivos],
    }
    (base.parent / "arbol.json").write_text(json.dumps(arbol), encoding="utf-8")
    return base, base.parent / "arbol.json"


def test_pipeline_end_to_end_until_silver(sandbox, tmp_path, monkeypatch):
    fuente, arbol = miniatura(tmp_path / "descarga")
    monkeypatch.setenv("SPRSOUND_DIR", str(fuente))
    monkeypatch.setenv("SPRSOUND_TREE_JSON", str(arbol))
    resultados = pipeline.run(["ingest", "transform"])
    assert resultados["ingest"]["files"] == 11
    silver = resultados["transform"]
    assert silver["archivos_wav"] == silver["archivos_json"] == 4
    assert silver["grabaciones"] == {"rows_in": 4, "rows_valid": 4, "rows_quarantined": 0, "rows_holdout": 0}
    assert silver["eventos"] == {"rows_in": 5, "rows_valid": 5, "rows_quarantined": 0, "rows_holdout": 0}

    grab = pd.read_parquet(sandbox / "data/02_silver/grabaciones.parquet")
    ev = pd.read_parquet(sandbox / "data/02_silver/eventos.parquet")
    assert set(ev["id_grabacion"]) <= set(grab["id_grabacion"])
    assert len(grab) == 4 and grab["commit_fuente"].eq(silver["commit_fuente"]).all()
    # La partición sale de la carpeta del JSON; el paciente de inter no está en train y el de intra sí (como en la fuente)
    pacientes = ev.groupby(ev["particion_oficial"] + "/" + ev["subconjunto"].fillna("-"))["id_paciente"].agg(set)
    assert pacientes["train/-"] == {"30000001", "30000002"}
    assert pacientes["test/inter"] == {"40000001"} and not pacientes["test/inter"] & pacientes["train/-"]
    assert pacientes["test/intra"] <= pacientes["train/-"]
    # Banderas presentes, sin filtrar filas
    assert ev["es_mixto"].sum() == 1 and ev["grabacion_mala_calidad"].sum() == 1
    assert (ev["duracion_real_s"] == ev["n_muestras"] / 8000).all()
    assert (ev["senal"].map(len) == ev["n_muestras"]).all()

    tablas = manifest("tables")["files"]
    assert {"silver/grabaciones", "silver/eventos"} <= tablas.keys()
    huellas = {k: tablas[k]["sha256"] for k in ("silver/grabaciones", "silver/eventos")}
    pipeline.run(["ingest", "transform"])  # repetir no cambia bronze ni silver
    assert {k: manifest("tables")["files"][k]["sha256"] for k in huellas} == huellas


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
