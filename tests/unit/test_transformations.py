"""silver de SPRSound (SPR-004): nombres, fuentes, cuarentena por lectura, eventos sin relleno y banderas sin filtro.

Los archivos son inventados (miniatura de la estructura de BioCAS2022); nunca se usa el audio real.
"""

import ast
import json
import wave
from pathlib import Path

import numpy as np
import pandas as pd
import pytest
import yaml

from sprsound_multiscale.core.contracts import check, load_contract
from sprsound_multiscale.ingestion import ingest as ing
from sprsound_multiscale.transformations import build as tr

ROOT = Path(__file__).resolve().parents[2]
COMMIT = "a" * 40
CFG = {
    "repo_url": "https://github.com/SJTU-YONGFU-RESEARCH-GRP/SPRSound",
    "commit": COMMIT,
    "license": "CC BY 4.0",
    "folders": [
        "BioCAS2022/train2022_wav",
        "BioCAS2022/train2022_json",
        "BioCAS2022/test2022_wav",
        "BioCAS2022/test2022_json",
    ],
    "files": ["LICENSE"],
}
# (carpeta del JSON, carpeta del WAV, nombre) -> (etiqueta de la grabación, eventos (start, end, type))
MINIATURA = {
    ("train2022_json", "train2022_wav", "10000001_3.4_0_p1_1"): ("Normal", [("0", "100", "Normal"), ("100", "105", "Fine Crackle")]),
    ("train2022_json", "train2022_wav", "10000002_5.0_1_p2_2"): ("Poor Quality", [("10", "200", "Wheeze+Crackle")]),
    ("test2022_json/inter_test_json", "test2022_wav", "20000001_7.1_1_p3_3"): ("CAS", [("0", "250", "Wheeze")]),
    ("test2022_json/intra_test_json", "test2022_wav", "10000001_3.4_0_p4_4"): ("DAS", [("50", "150", "Coarse Crackle")]),
}
N_MUESTRAS = 4000


def escribir_wav(path, n):
    with wave.open(str(path), "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(8000)
        w.writeframes((np.arange(n) % 7 * 1000).astype("<i2").tobytes())


def miniatura(base, train_wav_invalido=False):
    """Dos grabaciones de train, una inter y una intra. Opcionalmente, un WAV de train ilegible."""
    for (carpeta_json, carpeta_wav, nombre), (etiqueta, eventos) in MINIATURA.items():
        js, wv = base / "BioCAS2022" / carpeta_json, base / "BioCAS2022" / carpeta_wav
        js.mkdir(parents=True, exist_ok=True)
        wv.mkdir(parents=True, exist_ok=True)
        contenido = {"record_annotation": etiqueta, "event_annotation": [{"start": s, "end": e, "type": t} for s, e, t in eventos]}
        (js / f"{nombre}.json").write_text(json.dumps(contenido), encoding="utf-8")
        escribir_wav(wv / f"{nombre}.wav", N_MUESTRAS)
    if train_wav_invalido:
        (base / "BioCAS2022" / "train2022_wav" / "10000002_5.0_1_p2_2.wav").write_bytes(b"RIFF no es audio")
    (base / "LICENSE").write_text("CC BY 4.0", encoding="utf-8")
    return base


def arbol(base):
    archivos = [p for p in base.rglob("*") if p.is_file()]
    return {
        "truncated": False,
        "tree": [{"path": p.relative_to(base).as_posix(), "type": "blob", "sha": ing.git_blob_sha1(p)} for p in archivos],
    }


def permitir_cuarentena(sandbox, tasa=1.0):
    for tabla in ("grabaciones", "eventos"):
        ruta = sandbox / "contracts" / "silver" / f"{tabla}.odcs.yaml"
        contrato = yaml.safe_load(ruta.read_text(encoding="utf-8"))
        contrato["customProperties"] = [{"property": "maxQuarantineRate", "value": tasa}]
        ruta.write_text(yaml.safe_dump(contrato, allow_unicode=True), encoding="utf-8")


def cargar(tmp_path, **opciones):
    fuente = miniatura(tmp_path / "descarga", **opciones)
    ing.ingest_sprsound(fuente, CFG, arbol(fuente))
    return tr.run()


def leer(sandbox, carpeta, tabla):
    return pd.read_parquet(sandbox / "data" / carpeta / f"{tabla}.parquet")


# ---------------------------------------------------------------- nombres
@pytest.mark.parametrize(
    "nombre, paciente",
    [("40069321_15.3_0_p1_981", "40069321"), ("65058931_3.4_1_p2_1086", "65058931"), ("41143022_0.8_1_p4_1700", "41143022")],
)
def test_id_paciente_from_real_names(nombre, paciente):
    assert tr.extraer_id_paciente(nombre) == paciente


def test_name_fields_are_parsed():
    assert tr.parsear_nombre("65058931_3.4_1_p2_1086") == {
        "id_paciente": "65058931",
        "edad_anios": 3.4,
        "genero": "femenino",
        "punto": "p2",
    }


@pytest.mark.parametrize(
    "nombre",
    ["40069321_15.3_2_p1_981", "40069321_15.3_0_p5_981", "40069321_15.3_0_p1", "40069321-15.3-0-p1-981", "abc", "", None],
)
def test_malformed_name_is_rejected(nombre):
    with pytest.raises(tr.NombreInvalido):
        tr.extraer_id_paciente(nombre)


# ---------------------------------------------------------------- fuentes de bronze
def registros(**extra):
    base = {
        f"{fuente}/x/a": {"source": fuente, "origin": f"repo@{COMMIT}:{fuente}/a"}
        for fuente in [*tr.FUENTES_JSON, *tr.FUENTES_WAV, "sprsound", "sprsound/BioCAS2022"]
    }
    return {**base, **extra}


def test_documentation_sources_are_excluded_and_commit_is_returned():
    assert tr.commit_y_fuentes(registros()) == COMMIT


def test_unknown_source_stops_the_load():
    with pytest.raises(tr.TransformacionError, match="no tiene regla de partición"):
        tr.commit_y_fuentes(registros(z={"source": "sprsound/BioCAS2022/test2022_json", "origin": f"r@{COMMIT}:x"}))


def test_mixed_commits_stop_the_load():
    with pytest.raises(tr.TransformacionError, match="un solo commit"):
        tr.commit_y_fuentes(registros(z={"source": "sprsound/BioCAS2022/train2022_wav", "origin": f"r@{'b' * 40}:x"}))


# ---------------------------------------------------------------- cuarentena por lectura
def test_unreadable_wav_goes_to_quarantine_without_stopping_the_load(sandbox, tmp_path):
    permitir_cuarentena(sandbox)
    resumen = cargar(tmp_path, train_wav_invalido=True)
    for tabla in ("grabaciones", "eventos"):
        r = resumen[tabla]
        assert r["rows_in"] == r["rows_valid"] + r["rows_quarantined"]
    assert resumen["grabaciones"] == {"rows_in": 4, "rows_valid": 3, "rows_quarantined": 1, "rows_holdout": 0}
    assert resumen["eventos"]["rows_in"] == resumen["eventos_en_json"] == 5
    assert resumen["eventos"]["rows_quarantined"] == 1
    cuarentena = leer(sandbox, "quarantine", "grabaciones")
    assert cuarentena["id_grabacion"].tolist() == ["10000002_5.0_1_p2_2"]
    assert cuarentena["motivo_rechazo"].str.startswith("WAV ilegible").all()
    assert "motivo_rechazo" in cuarentena["_reason"].iloc[0]
    assert leer(sandbox, "quarantine", "eventos")["motivo_rechazo"].str.contains("grabación en cuarentena").all()


def test_default_quarantine_limit_stops_a_mostly_broken_batch(sandbox, tmp_path):
    with pytest.raises(ValueError, match="supera el límite"):
        cargar(tmp_path, train_wav_invalido=True)


# ---------------------------------------------------------------- eventos
def test_events_keep_flags_real_duration_and_recording_centering(sandbox, tmp_path):
    resumen = cargar(tmp_path)
    assert resumen["grabaciones"]["rows_quarantined"] == resumen["eventos"]["rows_quarantined"] == 0
    ev = leer(sandbox, "02_silver", "eventos").set_index("id_evento")
    corto = ev.loc["10000001_3.4_0_p1_1_e01"]  # 5 ms: 40 muestras, sin relleno a 512
    assert (corto["inicio_muestra"], corto["fin_muestra"], corto["n_muestras"]) == (800, 840, 40)
    assert corto["duracion_real_s"] == 40 / 8000 and len(corto["senal"]) == 40
    assert corto["clase"] == "Discontinuo" and corto["tipo_evento"] == "Fine Crackle"
    mixto = ev.loc["10000002_5.0_1_p2_2_e00"]  # mixto y de mala calidad: se marca, no se filtra
    assert bool(mixto["es_mixto"]) and bool(mixto["grabacion_mala_calidad"]) and pd.isna(mixto["clase"])
    x = (np.arange(N_MUESTRAS) % 7 * 1000).astype(np.float32) / 32768
    np.testing.assert_allclose(ev.loc["10000001_3.4_0_p1_1_e00", "senal"], (x - x.mean())[0:800], atol=1e-6)
    grab = leer(sandbox, "02_silver", "grabaciones").set_index("id_grabacion")
    assert grab.loc["20000001_7.1_1_p3_3", ["particion_oficial", "subconjunto"]].tolist() == ["test", "inter"]
    assert grab.loc["10000001_3.4_0_p4_4", ["particion_oficial", "subconjunto"]].tolist() == ["test", "intra"]
    assert grab.loc["10000001_3.4_0_p1_1", "particion_oficial"] == "train" and pd.isna(grab.loc["10000001_3.4_0_p1_1", "subconjunto"])


def fila_unida(eventos, n=N_MUESTRAS, etiqueta="Normal"):
    unidos = pd.DataFrame(
        {
            "grupo": ["train"],
            "id_grabacion": ["10000001_3.4_0_p1_1"],
            "fs": [8000],
            "n_muestras": [n],
            "senal": pd.Series([np.zeros(n, dtype=np.float32)], dtype="object"),
            "error_wav": [None],
            "archivo_wav": ["w"],
            "anotacion_grabacion": [etiqueta],
            "anotacion_eventos": pd.Series([eventos], dtype="object"),
            "error_json": [None],
            "archivo_json": ["j"],
            "particion_oficial": ["train"],
            "subconjunto": [None],
            "emparejado": ["both"],
        }
    )
    grab = tr.construir_grabaciones(unidos, COMMIT)
    return grab, tr.construir_eventos(unidos, grab)


@pytest.mark.parametrize(
    "evento, motivo",
    [
        ({"start": "300", "end": "300", "type": "Normal"}, "fin_ms <= inicio_ms"),
        ({"start": "400", "end": "600", "type": "Normal"}, "fuera de la grabación"),
        ({"start": "0", "end": "100", "type": "Crackle?"}, "tipo de evento desconocido"),
        ({"start": "a", "end": "100", "type": "Normal"}, "no son enteros"),
    ],
)
def test_invalid_events_are_quarantined_with_reason(evento, motivo):
    grab, ev = fila_unida([{"start": "0", "end": "100", "type": "Normal"}, evento])
    reporte = check(ev, load_contract(ROOT / "contracts/silver/eventos.odcs.yaml"), resolve=lambda _: grab)
    assert reporte.bad_rows.tolist() == [False, True]
    assert motivo in ev.loc[1, "motivo_rechazo"]


def test_unknown_event_type_is_not_guessed():
    _, ev = fila_unida([{"start": "0", "end": "100", "type": "crackle"}])
    assert pd.isna(ev.loc[0, "clase"]) and not bool(ev.loc[0, "es_mixto"])


def test_poor_quality_recording_is_flagged_not_dropped():
    grab, ev = fila_unida([{"start": "0", "end": "100", "type": "Normal"}], etiqueta="Poor Quality")
    reporte = check(ev, load_contract(ROOT / "contracts/silver/eventos.odcs.yaml"), resolve=lambda _: grab)
    assert len(ev) == 1 and bool(ev.loc[0, "grabacion_mala_calidad"]) and not reporte.bad_rows.any()


# ---------------------------------------------------------------- reglas de código y contratos
def test_transformations_use_explicit_checks_not_assert():
    for path in (ROOT / "src/sprsound_multiscale/transformations").rglob("*.py"):
        nodos = ast.walk(ast.parse(path.read_text(encoding="utf-8")))
        assert not [n.lineno for n in nodos if isinstance(n, ast.Assert)], path


def test_signal_contract_uses_only_supported_array_options():
    contrato = load_contract(ROOT / "contracts/silver/eventos.odcs.yaml")
    senal = next(p for p in contrato["schema"][0]["properties"] if p["name"] == "senal")
    assert senal["logicalType"] == "array" and senal["required"] is True
    assert set(senal) <= {"name", "logicalType", "required", "description", "logicalTypeOptions"}
    assert set(senal["logicalTypeOptions"]) == {"minItems", "maxItems"}
