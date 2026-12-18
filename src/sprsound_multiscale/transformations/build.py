"""Etapa silver de SPRSound (entrega BioCAS2022): `grabaciones` (una fila por grabación) y `eventos` (una por evento).

Reglas (docs/architecture.md secciones 4.1 y 4.2; ADR-001; ADR-002):
- La partición oficial sale de la carpeta del JSON en bronze, por igualdad exacta de la fuente. La fuente del WAV no
  define partición. Una fuente desconocida detiene la carga; las de documentación se excluyen de forma explícita.
- Ningún archivo ilegible detiene la carga: el lector se envuelve, `LecturaError` se captura y la grabación (y sus
  eventos, si los hay) van a cuarentena con su motivo en `motivo_rechazo`. Filas de entrada = válidas + cuarentena.
- Las exclusiones científicas (evento mixto, grabación de mala calidad) son banderas, no filtros: las aplica
  `features` según G2 (SPR-006).
- Ninguna operación aprende de varios registros: el centrado usa la media de la propia grabación.
"""

from __future__ import annotations

import re
from collections.abc import Callable
from pathlib import Path

import numpy as np
import pandas as pd

from ..core.layers import LayerIO, manifest
from ..core.lectores import LecturaError, leer_json, leer_wav


class TransformacionError(RuntimeError):
    """El lote de bronze no se puede convertir a silver sin una decisión humana (fuente desconocida, commits mezclados)."""


class NombreInvalido(ValueError):
    """El nombre de archivo no sigue el formato paciente_edad_género_punto_número de SPRSound."""


# Formato observado en los 5 366 WAV y JSON de bronze (commit bca1e514, 0 excepciones; README de BioCAS2022).
PATRON_NOMBRE = re.compile(r"(?P<paciente>\d+)_(?P<edad>\d+(?:\.\d+)?)_(?P<genero>[01])_(?P<punto>p[1-4])_(?P<numero>\d+)")
GENERO = {"0": "masculino", "1": "femenino"}
# Mapeo del notebook de antecedentes (CAS / DAS, Zhang et al. 2022, sección II). Wheeze+Crackle no tiene clase.
CLASE = {
    "Normal": "Normal",
    "Wheeze": "Continuo",
    "Rhonchi": "Continuo",
    "Stridor": "Continuo",
    "Fine Crackle": "Discontinuo",
    "Coarse Crackle": "Discontinuo",
}
TIPO_MIXTO = "Wheeze+Crackle"
TIPOS_EVENTO = frozenset({*CLASE, TIPO_MIXTO})
ETIQUETA_MALA_CALIDAD = "Poor Quality"

# fuente del JSON -> (particion_oficial, subconjunto, grupo de WAV con el que se une)
FUENTES_JSON = {
    "sprsound/BioCAS2022/train2022_json": ("train", None, "train"),
    "sprsound/BioCAS2022/test2022_json/inter_test_json": ("test", "inter", "test"),
    "sprsound/BioCAS2022/test2022_json/intra_test_json": ("test", "intra", "test"),
}
FUENTES_WAV = {
    "sprsound/BioCAS2022/train2022_wav": "train",
    "sprsound/BioCAS2022/test2022_wav": "test",
}
FUENTES_DOCUMENTACION = frozenset({"sprsound", "sprsound/BioCAS2022"})  # LICENSE y README: no entran a silver
PATRON_ORIGEN = re.compile(r".+@(?P<commit>[0-9a-f]{40}):.+")

COLUMNAS_GRABACIONES = [
    "id_grabacion", "id_paciente", "edad_anios", "genero", "punto", "particion_oficial", "subconjunto",
    "etiqueta_grabacion", "mala_calidad", "fs", "n_muestras", "duracion_s", "n_eventos", "archivo_wav",
    "archivo_json", "commit_fuente", "motivo_rechazo",
]  # fmt: skip
COLUMNAS_EVENTOS = [
    "id_evento", "id_grabacion", "id_paciente", "particion_oficial", "subconjunto", "indice_evento", "tipo_evento",
    "clase", "es_mixto", "grabacion_mala_calidad", "inicio_ms", "fin_ms", "inicio_muestra", "fin_muestra",
    "n_muestras", "duracion_real_s", "senal", "motivo_rechazo",
]  # fmt: skip


# ---------------------------------------------------------------- reglas puras
def parsear_nombre(nombre: str) -> dict:
    """id_paciente, edad, género y punto de auscultación desde `paciente_edad_género_punto_número`."""
    coincide = PATRON_NOMBRE.fullmatch(nombre) if isinstance(nombre, str) else None
    if coincide is None:
        raise NombreInvalido(f"'{nombre}' no sigue el formato paciente_edad_género_punto_número")
    return {
        "id_paciente": coincide["paciente"],
        "edad_anios": float(coincide["edad"]),
        "genero": GENERO[coincide["genero"]],
        "punto": coincide["punto"],
    }


def extraer_id_paciente(nombre: str) -> str:
    return parsear_nombre(nombre)["id_paciente"]


def commit_y_fuentes(registros: dict) -> str:
    """Comprueba las fuentes del manifiesto de bronze y devuelve el único commit de origen.

    Lanza TransformacionError si hay una fuente que no está en las tablas de arriba, un `origin` sin commit o más de
    un commit: mezclar versiones de la fuente no es un problema de filas, es un lote inválido.
    """
    conocidas = FUENTES_JSON.keys() | FUENTES_WAV.keys()
    commits: set[str] = set()
    for clave, registro in registros.items():
        fuente = registro["source"]
        if fuente in FUENTES_DOCUMENTACION:
            continue
        if fuente not in conocidas:
            raise TransformacionError(f"bronze/{clave}: la fuente '{fuente}' no tiene regla de partición")
        coincide = PATRON_ORIGEN.fullmatch(str(registro.get("origin", "")))
        if coincide is None:
            raise TransformacionError(f"bronze/{clave}: el origin no indica el commit de la fuente")
        commits.add(coincide["commit"])
    if len(commits) != 1:
        raise TransformacionError(f"se esperaba un solo commit de la fuente en bronze y hay {len(commits)}: {sorted(commits)}")
    faltan = sorted(conocidas - {r["source"] for r in registros.values()})
    if faltan:
        raise TransformacionError(f"bronze no tiene lotes de {faltan}")
    return commits.pop()


def lector_seguro(lector: Callable[[Path], pd.DataFrame]) -> Callable[[Path], pd.DataFrame]:
    """Envuelve un lector de core.lectores: un LecturaError se vuelve una fila con `error_lectura`, no una excepción."""

    def leer(path: Path) -> pd.DataFrame:
        try:
            return lector(path).assign(error_lectura=None)
        except LecturaError as exc:
            return pd.DataFrame({"id_grabacion": [Path(path).stem], "error_lectura": [str(exc)]})

    return leer


def _unir_motivos(*motivos) -> str | None:
    presentes = [m for m in motivos if isinstance(m, str) and m]
    return "; ".join(presentes) if presentes else None


def _texto(valor) -> str | None:
    return valor if isinstance(valor, str) else None


def unir_archivos(wav: pd.DataFrame, js: pd.DataFrame) -> pd.DataFrame:
    """Une WAV y JSON por (grupo, id_grabacion). Una fila por grabación; las que no se emparejan quedan con motivo.

    `wav` trae id_grabacion, fs, n_muestras, senal, error_lectura, _source_file y grupo. `js` trae id_grabacion,
    anotacion_grabacion, anotacion_eventos, error_lectura, _source_file, grupo, particion_oficial y subconjunto.
    """
    w = wav.rename(columns={"error_lectura": "error_wav", "_source_file": "archivo_wav"})
    j = js.rename(columns={"error_lectura": "error_json", "_source_file": "archivo_json"})
    for col in ("fs", "n_muestras", "senal"):
        if col not in w:
            w[col] = None
    for col in ("anotacion_grabacion", "anotacion_eventos"):
        if col not in j:
            j[col] = None
    unidos = w.merge(j, on=["grupo", "id_grabacion"], how="outer", indicator="emparejado", validate="one_to_one")
    return unidos.sort_values(["grupo", "id_grabacion"]).reset_index(drop=True)


def construir_grabaciones(unidos: pd.DataFrame, commit: str) -> pd.DataFrame:
    filas = []
    for r in unidos.itertuples(index=False):
        motivos = []
        if r.emparejado == "left_only":
            motivos.append("WAV sin JSON")
        elif r.emparejado == "right_only":
            motivos.append("JSON sin WAV")
        if _texto(r.error_wav):
            motivos.append(f"WAV ilegible: {r.error_wav}")
        if _texto(r.error_json):
            motivos.append(f"JSON ilegible: {r.error_json}")
        try:
            nombre = parsear_nombre(r.id_grabacion)
        except NombreInvalido as exc:
            motivos.append(f"nombre mal formado: {exc}")
            nombre = {"id_paciente": None, "edad_anios": np.nan, "genero": None, "punto": None}
        etiqueta = _texto(r.anotacion_grabacion)
        eventos = r.anotacion_eventos if isinstance(r.anotacion_eventos, list) else None
        fs = r.fs if pd.notna(r.fs) else None
        n = r.n_muestras if pd.notna(r.n_muestras) else None
        filas.append(
            {
                "id_grabacion": r.id_grabacion,
                **nombre,
                "particion_oficial": _texto(r.particion_oficial),
                "subconjunto": _texto(r.subconjunto),
                "etiqueta_grabacion": etiqueta,
                "mala_calidad": None if etiqueta is None else etiqueta == ETIQUETA_MALA_CALIDAD,
                "fs": fs,
                "n_muestras": n,
                "duracion_s": n / fs if fs and n is not None else np.nan,
                "n_eventos": None if eventos is None else len(eventos),
                "archivo_wav": _texto(r.archivo_wav),
                "archivo_json": _texto(r.archivo_json),
                "commit_fuente": commit,
                "motivo_rechazo": _unir_motivos(*motivos),
            }
        )
    df = pd.DataFrame(filas, columns=COLUMNAS_GRABACIONES)
    return df.astype(
        {
            "edad_anios": "float64",
            "mala_calidad": "boolean",
            "fs": "Int64",
            "n_muestras": "Int64",
            "duracion_s": "float64",
            "n_eventos": "Int64",
        }
    )


def _entero(valor) -> int | None:
    """Convierte start/end del JSON (en SPRSound llegan como texto, p. ej. "1234") a entero, sin redondear."""
    if isinstance(valor, bool):
        return None
    if isinstance(valor, (int, np.integer)):
        return int(valor)
    if isinstance(valor, str) and re.fullmatch(r"-?\d+", valor.strip()):
        return int(valor.strip())
    return None


def eventos_de_grabacion(r, grabacion: pd.Series) -> list[dict]:
    """Eventos de una fila de `unir_archivos`. La señal se centra con la media de su grabación y no se rellena."""
    eventos = r.anotacion_eventos if isinstance(r.anotacion_eventos, list) else []
    senal = r.senal if isinstance(r.senal, np.ndarray) else None
    centrada = (senal - np.float32(senal.mean(dtype=np.float64))).astype(np.float32) if senal is not None and senal.size else senal
    fs = int(r.fs) if pd.notna(r.fs) else None
    filas = []
    for i, e in enumerate(eventos):
        motivos = []
        if _texto(grabacion["motivo_rechazo"]):
            motivos.append("grabación en cuarentena")
        if not isinstance(e, dict):
            motivos.append("el evento no es un objeto JSON")
            e = {}
        tipo = _texto(e.get("type"))
        if tipo not in TIPOS_EVENTO:
            motivos.append(f"tipo de evento desconocido: {e.get('type')!r}")
        ini_ms, fin_ms = _entero(e.get("start")), _entero(e.get("end"))
        if ini_ms is None or fin_ms is None:
            motivos.append(f"start/end no son enteros: {e.get('start')!r}, {e.get('end')!r}")
        elif fin_ms <= ini_ms:
            motivos.append("fin_ms <= inicio_ms")
        ini_m = fin_m = None
        segmento = None
        if ini_ms is not None and fin_ms is not None and fs:
            ini_m, fin_m = int(ini_ms * fs / 1000), int(fin_ms * fs / 1000)  # igual que el notebook de antecedentes
            if centrada is not None:
                if ini_m < 0 or fin_m > centrada.size:
                    motivos.append(f"evento fuera de la grabación: muestras [{ini_m}, {fin_m}) de {centrada.size}")
                segmento = np.ascontiguousarray(centrada[max(ini_m, 0) : max(fin_m, 0)])
        n = None if segmento is None else int(segmento.size)
        filas.append(
            {
                "id_evento": f"{r.id_grabacion}_e{i:02d}",
                "id_grabacion": r.id_grabacion,
                "id_paciente": grabacion["id_paciente"],
                "particion_oficial": grabacion["particion_oficial"],
                "subconjunto": grabacion["subconjunto"],
                "indice_evento": i,
                "tipo_evento": tipo,
                "clase": CLASE.get(tipo),
                "es_mixto": tipo == TIPO_MIXTO,
                "grabacion_mala_calidad": grabacion["mala_calidad"],
                "inicio_ms": ini_ms,
                "fin_ms": fin_ms,
                "inicio_muestra": ini_m,
                "fin_muestra": fin_m,
                "n_muestras": n,
                "duracion_real_s": n / fs if n is not None and fs else np.nan,  # muestras reales / fs, sin relleno
                "senal": segmento,
                "motivo_rechazo": _unir_motivos(*motivos),
            }
        )
    return filas


def construir_eventos(unidos: pd.DataFrame, grabaciones: pd.DataFrame) -> pd.DataFrame:
    if len(unidos) != len(grabaciones) or not unidos["id_grabacion"].reset_index(drop=True).equals(
        grabaciones["id_grabacion"].reset_index(drop=True)
    ):
        raise TransformacionError("unidos y grabaciones no están alineados fila a fila")
    filas = []
    for r, (_, g) in zip(unidos.itertuples(index=False), grabaciones.iterrows(), strict=True):
        filas.extend(eventos_de_grabacion(r, g))
    df = pd.DataFrame(filas, columns=COLUMNAS_EVENTOS)
    df["senal"] = pd.Series(list(df["senal"]), dtype="object", index=df.index)
    return df.astype(
        {
            "indice_evento": "Int64",
            "es_mixto": "boolean",
            "grabacion_mala_calidad": "boolean",
            "inicio_ms": "Int64",
            "fin_ms": "Int64",
            "inicio_muestra": "Int64",
            "fin_muestra": "Int64",
            "n_muestras": "Int64",
            "duracion_real_s": "float64",
        }
    )


# ---------------------------------------------------------------- ejecución
def leer_bronze(io: LayerIO) -> tuple[pd.DataFrame, pd.DataFrame]:
    """Lee las cinco fuentes de datos de bronze con los lectores envueltos y les añade grupo y partición."""
    wav = pd.concat(
        [io.read_raw(fuente, reader=lector_seguro(leer_wav)).assign(grupo=grupo) for fuente, grupo in FUENTES_WAV.items()],
        ignore_index=True,
    )
    js = pd.concat(
        [
            io.read_raw(fuente, reader=lector_seguro(leer_json)).assign(grupo=grupo, particion_oficial=part, subconjunto=sub)
            for fuente, (part, sub, grupo) in FUENTES_JSON.items()
        ],
        ignore_index=True,
    )
    return wav, js


def run() -> dict:
    io = LayerIO(__name__)
    commit = commit_y_fuentes(manifest("bronze")["files"])
    wav, js = leer_bronze(io)
    unidos = unir_archivos(wav, js)
    del wav
    grabaciones = construir_grabaciones(unidos, commit)
    eventos = construir_eventos(unidos, grabaciones)
    del unidos
    resumen_g = io.write("silver", "grabaciones", grabaciones)
    resumen_e = io.write("silver", "eventos", eventos)
    return {
        "commit_fuente": commit,
        "archivos_wav": int(grabaciones["archivo_wav"].notna().sum()),
        "archivos_json": int(grabaciones["archivo_json"].notna().sum()),
        "eventos_en_json": int(grabaciones["n_eventos"].fillna(0).sum()),
        "grabaciones": resumen_g,
        "eventos": resumen_e,
    }
