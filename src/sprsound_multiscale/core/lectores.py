"""Lectores de archivos de bronze para `LayerIO.read_raw(fuente, reader=...)`: una fila por archivo.

Viven en `core` porque solo `core` e `ingestion` pueden abrir archivos (regla V05 de validate.py). No transforman: el
centrado, el recorte y la validación del contenido son decisiones de `transformations` y de los contratos de silver.
Un archivo ilegible o con un formato distinto del esperado lanza `LecturaError` (subclase de ValueError), para que
quien lee pueda distinguirlo de un error de programación y mandar la grabación a cuarentena con su motivo.
"""

from __future__ import annotations

import json
import wave
from pathlib import Path

import numpy as np
import pandas as pd

FS = 8000  # Hz: SPRSound graba a 8 kHz, mono, 16 bits
CANALES = 1
BYTES_POR_MUESTRA = 2
ESCALA_INT16 = 32768.0  # int16 / 32768 queda en [-1, 1)
LFS_PREFIJO = b"version https://git-lfs"


class LecturaError(ValueError):
    """El archivo no se puede leer o no tiene el formato esperado."""


def leer_wav(path: Path) -> pd.DataFrame:
    """Devuelve id_grabacion, fs, n_muestras y senal (np.ndarray float32 en [-1, 1), sin centrar ni recortar).

    Usa `wave` de la biblioteca estándar: según el notebook de antecedentes, otros lectores rechazan la cabecera de
    SPRSound. Exige mono, 16 bits, 8000 Hz y sin compresión; rechaza punteros de Git LFS y archivos truncados.
    """
    path = Path(path)
    with path.open("rb") as fh:
        if fh.read(len(LFS_PREFIJO)) == LFS_PREFIJO:
            raise LecturaError(f"{path.name}: es un puntero de Git LFS, no audio")
    try:
        with wave.open(str(path), "rb") as w:
            formato = (w.getnchannels(), w.getsampwidth(), w.getframerate(), w.getcomptype())
            n_muestras = w.getnframes()
            datos = w.readframes(n_muestras)
    except (wave.Error, EOFError) as exc:
        raise LecturaError(f"{path.name}: no es un WAV legible ({exc})") from exc
    esperado = (CANALES, BYTES_POR_MUESTRA, FS, "NONE")
    if formato != esperado:
        raise LecturaError(f"{path.name}: (canales, bytes por muestra, Hz, compresión) = {formato}; se espera {esperado}")
    if len(datos) != n_muestras * BYTES_POR_MUESTRA:
        raise LecturaError(f"{path.name}: la cabecera declara {n_muestras} muestras y el archivo trae {len(datos) // 2}")
    senal = np.frombuffer(datos, dtype="<i2").astype(np.float32) / np.float32(ESCALA_INT16)
    return pd.DataFrame(
        {
            "id_grabacion": [path.stem],
            "fs": [FS],
            "n_muestras": [n_muestras],
            "senal": pd.Series([senal], dtype="object"),
        }
    )


def leer_json(path: Path) -> pd.DataFrame:
    """Devuelve id_grabacion, anotacion_grabacion y anotacion_eventos de un JSON de anotaciones de SPRSound.

    `anotacion_grabacion` sale de `record_annotation` o, si no existe, de `recording_annotation` (las dos variantes
    aparecen en SPRSound según el notebook). Una clave ausente queda nula: la regla de validez está en el contrato
    de silver. `anotacion_eventos` es la lista `event_annotation` tal como viene, sin convertir tipos.
    """
    path = Path(path)
    try:
        contenido = json.loads(path.read_text(encoding="utf-8"))
    except (UnicodeDecodeError, json.JSONDecodeError) as exc:
        raise LecturaError(f"{path.name}: no es un JSON legible ({exc})") from exc
    if not isinstance(contenido, dict):
        raise LecturaError(f"{path.name}: se espera un objeto JSON y llegó {type(contenido).__name__}")
    claves = [c for c in ("record_annotation", "recording_annotation") if c in contenido]
    if len(claves) == 2 and contenido[claves[0]] != contenido[claves[1]]:
        raise LecturaError(f"{path.name}: record_annotation y recording_annotation no coinciden")
    eventos = contenido.get("event_annotation")
    if eventos is not None and not isinstance(eventos, list):
        raise LecturaError(f"{path.name}: event_annotation no es una lista")
    return pd.DataFrame(
        {
            "id_grabacion": [path.stem],
            "anotacion_grabacion": [contenido[claves[0]] if claves else None],
            "anotacion_eventos": pd.Series([eventos], dtype="object"),
        }
    )
