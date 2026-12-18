"""Integridad y fuga de SPRSound en silver y en el manifiesto de bronze (SPR-005). Detalle: reports/data_integrity.md.

La fuga se comprueba en la clave de entidad (`id_paciente`), no en la fila. Las pruebas sobre datos se omiten si las
tablas no existen (por ejemplo, en CI, donde no hay datos).
"""

import json
from pathlib import Path

import pandas as pd
import pytest

ROOT = Path(__file__).resolve().parents[2]
SILVER = ROOT / "data" / "02_silver"
MANIFIESTO = ROOT / "data" / "manifests" / "bronze.json"

# Única copia exacta de audio entre particiones, observada en la fuente el 2026-12-18 (mismo paciente, train e intra).
DUPLICADOS_CONOCIDOS = {frozenset({"41279835_14.1_0_p1_2050", "41279835_14.1_0_p1_2945"})}


def compartidos(df: pd.DataFrame, a: str, b: str) -> set[str]:
    """Pacientes presentes en los dos grupos (`train`, `inter`, `intra`)."""
    grupo = df["subconjunto"].fillna("train")
    return set(df.loc[grupo == a, "id_paciente"]) & set(df.loc[grupo == b, "id_paciente"])


def copias_exactas(archivos: dict) -> set[frozenset]:
    """Grupos de grabaciones cuyo WAV tiene el mismo SHA-256."""
    por_hash: dict[str, set[str]] = {}
    for clave, datos in archivos.items():
        if clave.endswith(".wav"):
            por_hash.setdefault(datos["sha256"], set()).add(Path(clave).stem)
    return {frozenset(nombres) for nombres in por_hash.values() if len(nombres) > 1}


@pytest.fixture(scope="module")
def grabaciones() -> pd.DataFrame:
    if not (SILVER / "grabaciones.parquet").is_file():
        pytest.skip("silver/grabaciones no existe en este equipo")
    return pd.read_parquet(SILVER / "grabaciones.parquet")


@pytest.fixture(scope="module")
def eventos() -> pd.DataFrame:
    if not (SILVER / "eventos.parquet").is_file():
        pytest.skip("silver/eventos no existe en este equipo")
    columnas = ["id_evento", "id_grabacion", "id_paciente", "particion_oficial", "subconjunto", "tipo_evento"]
    return pd.read_parquet(SILVER / "eventos.parquet", columns=columnas)


def test_conteos_coinciden_con_la_referencia(grabaciones):
    assert len(grabaciones) == 2683
    assert grabaciones["id_paciente"].nunique() == 292
    assert grabaciones["subconjunto"].fillna("train").value_counts().to_dict() == {"train": 1949, "intra": 379, "inter": 355}


def test_id_paciente_es_el_primer_campo_del_nombre(grabaciones):
    campos = grabaciones["id_grabacion"].str.split("_", expand=True)
    assert campos.shape[1] == 5
    assert (campos[0] == grabaciones["id_paciente"]).all()
    assert (grabaciones["id_paciente"].str.len() == 8).all()
    assert not grabaciones[["id_paciente", "genero"]].drop_duplicates()["id_paciente"].duplicated().any()


def test_ningun_paciente_de_inter_esta_en_train_ni_en_intra(grabaciones):
    assert compartidos(grabaciones, "train", "inter") == set()
    assert compartidos(grabaciones, "intra", "inter") == set()


def test_intra_comparte_todos_sus_pacientes_con_train(grabaciones):
    """Hecho de la fuente, no un permiso: intra no mide el desempeño en pacientes no vistos."""
    intra = set(grabaciones.loc[grabaciones["subconjunto"] == "intra", "id_paciente"])
    assert len(intra) == 162
    assert compartidos(grabaciones, "train", "intra") == intra


def test_eventos_heredan_paciente_y_particion_de_su_grabacion(grabaciones, eventos):
    columnas = ["id_paciente", "particion_oficial", "subconjunto"]
    unidos = eventos.merge(
        grabaciones[["id_grabacion", *columnas]], on="id_grabacion", how="left", suffixes=("", "_g"), validate="many_to_one"
    )
    assert len(unidos) == len(eventos) == 9089
    for columna in columnas:
        assert (unidos[columna].fillna("-") == unidos[f"{columna}_g"].fillna("-")).all(), columna


def test_copias_exactas_de_audio_son_solo_las_conocidas():
    archivos = json.loads(MANIFIESTO.read_text(encoding="utf-8"))["files"] if MANIFIESTO.is_file() else {}
    if not any(c.startswith("sprsound/") for c in archivos):
        pytest.skip("bronze de SPRSound no existe en este equipo")
    assert copias_exactas(archivos) == DUPLICADOS_CONOCIDOS


def test_las_comprobaciones_detectan_fuga_y_copias():
    """Caso negativo: un paciente repetido y un WAV repetido se detectan."""
    df = pd.DataFrame({"id_paciente": ["1", "2", "1"], "subconjunto": [None, None, "inter"]})
    assert compartidos(df, "train", "inter") == {"1"}
    archivos = {"s/a/1.wav": {"sha256": "x"}, "s/b/2.wav": {"sha256": "x"}, "s/c/3.wav": {"sha256": "y"}}
    assert copias_exactas(archivos) == {frozenset({"1", "2"})}
