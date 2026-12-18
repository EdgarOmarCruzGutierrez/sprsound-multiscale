"""Etapa bronze.

Modo "sprsound": copia a bronze, sin cambios, los archivos de SPRSound de una descarga local del commit fijado en
config/sources.toml. Cada archivo entra con LayerIO.ingest bajo la fuente `sprsound/<carpeta de origen>`, así la
carpeta oficial (train, test inter, test intra, ...) queda registrada sin renombrar ni filtrar nada.

Antes de copiar un solo archivo se comprueba el lote completo: que exista cada carpeta configurada, que cada archivo
coincida con su hash de blob de git según el listado del árbol del commit y que no falte ni sobre ninguno. El listado es
obligatorio (ADR-002, decisión 3; SPR-018): sin él no se copia nada, porque el manifiesto registraría un commit que nadie
comprobó. Si la descarga es un repositorio git, además su HEAD debe ser el commit configurado. Un lote incompleto o
alterado no entra a bronze (no se inventan lotes que no llegaron). La descarga en sí no está en este módulo: ver
docs/data_pipeline.md.

Modo "demo": la demo sintética de la plantilla, hasta que `make demo-clean` y SPR-004 la retiren.
"""

from __future__ import annotations

import hashlib
import json
import os
import subprocess
import tempfile
import tomllib
from pathlib import Path

import numpy as np
import pandas as pd

from ..core.layers import LayerIO
from ..core.project import root, seed

SOURCE_PREFIX = "sprsound"


class SourceError(RuntimeError):
    """La descarga local no coincide con lo que declara config/sources.toml."""


def load_config() -> dict:
    with (root() / "config" / "sources.toml").open("rb") as fh:
        return tomllib.load(fh)


def git_blob_sha1(path: Path) -> str:
    """Hash con el que git identifica el contenido de un archivo: sha1('blob <tamaño>\\0' + bytes)."""
    digest = hashlib.sha1(f"blob {path.stat().st_size}\0".encode(), usedforsecurity=False)
    with path.open("rb") as fh:
        for block in iter(lambda: fh.read(1 << 20), b""):
            digest.update(block)
    return digest.hexdigest()


def select_files(source_dir: Path, folders: list[str], files: list[str]) -> list[str]:
    """Rutas relativas (posix) de todo lo que entra: cada archivo bajo `folders`, más `files`. Orden estable."""
    selected: set[str] = set()
    for folder in folders:
        base = source_dir / folder
        if not base.is_dir():
            raise SourceError(f"falta la carpeta de la fuente: {folder}")
        found = [p for p in base.rglob("*") if p.is_file() and p.name != ".DS_Store"]
        if not found:
            raise SourceError(f"la carpeta de la fuente está vacía: {folder}")
        selected.update(p.relative_to(source_dir).as_posix() for p in found)
    for name in files:
        if not (source_dir / name).is_file():
            raise SourceError(f"falta el archivo de la fuente: {name}")
        selected.add(name)
    return sorted(selected)


def expected_from_tree(tree_listing: dict, folders: list[str], files: list[str]) -> dict[str, str]:
    """Ruta -> hash de blob esperado según el listado del commit, para las mismas carpetas y archivos."""
    if tree_listing.get("truncated"):
        raise SourceError("el listado del árbol está truncado: no sirve para comprobar el lote completo")
    prefixes = tuple(f"{folder.rstrip('/')}/" for folder in folders)
    return {
        entry["path"]: entry["sha"]
        for entry in tree_listing["tree"]
        if entry["type"] == "blob" and (entry["path"].startswith(prefixes) or entry["path"] in files)
    }


def verify_batch(source_dir: Path, selected: list[str], expected: dict[str, str]) -> None:
    """Falla si falta, sobra o difiere algún archivo respecto del commit. No copia nada."""
    missing = sorted(expected.keys() - set(selected))
    extra = sorted(set(selected) - expected.keys())
    changed = [name for name in selected if name in expected and git_blob_sha1(source_dir / name) != expected[name]]
    if missing or extra or changed:
        raise SourceError(
            f"la descarga no coincide con el commit: faltan {len(missing)} {missing[:3]}, sobran {len(extra)} {extra[:3]}, difieren {len(changed)} {changed[:3]}"
        )


def download_head(source_dir: Path) -> str | None:
    """Commit (git rev-parse HEAD) de la descarga, o None si la descarga no es un repositorio git."""
    if not (source_dir / ".git").exists():
        return None
    result = subprocess.run(["git", "-C", str(source_dir), "rev-parse", "HEAD"], capture_output=True, text=True, check=False)
    if result.returncode != 0:
        raise SourceError(f"la descarga tiene .git pero `git rev-parse HEAD` falló: {result.stderr.strip()[:200]}")
    return result.stdout.strip()


def verify_head(source_dir: Path, commit: str) -> None:
    """Falla si la descarga es un repositorio git cuyo HEAD no es el commit configurado."""
    head = download_head(source_dir)
    if head is not None and head != commit:
        raise SourceError(f"la descarga está en el commit {head}, no en el configurado {commit}")


def load_tree_listing(path: str, env_name: str = "SPRSOUND_TREE_JSON") -> dict:
    """Lee el listado del árbol del commit; sin listado no hay ingesta (ADR-002, decisión 3)."""
    if not path:
        raise SourceError(
            f"falta el listado del árbol del commit: define {env_name} con la respuesta de "
            "git/trees/<commit>?recursive=1 (ver docs/data_pipeline.md); sin él no se verifica la descarga"
        )
    tree_file = Path(path)
    if not tree_file.is_file():
        raise SourceError(f"no existe el listado del árbol indicado en {env_name}: {tree_file}")
    try:
        listing = json.loads(tree_file.read_text(encoding="utf-8"))
    except json.JSONDecodeError as exc:
        raise SourceError(f"el listado del árbol no es JSON válido: {exc}") from exc
    if not isinstance(listing, dict) or not isinstance(listing.get("tree"), list):
        raise SourceError("el listado del árbol no tiene la forma de git/trees (falta la lista `tree`)")
    return listing


def source_name(relative: str) -> str:
    """Fuente de bronze = prefijo + carpeta de origen; conserva la partición oficial en la ruta."""
    parent = Path(relative).parent.as_posix()
    return SOURCE_PREFIX if parent == "." else f"{SOURCE_PREFIX}/{parent}"


def ingest_sprsound(source_dir: Path, cfg: dict, tree_listing: dict | None = None) -> dict:
    """Comprueba el lote y lo copia a bronze. Idempotente: repetirlo no cambia el manifiesto.

    `tree_listing` es obligatorio; conserva el valor por defecto None solo para dar un SourceError claro en lugar de
    un TypeError. Todas las comprobaciones ocurren antes de la primera copia.
    """
    source_dir = Path(source_dir)
    folders, files = list(cfg["folders"]), list(cfg.get("files", []))
    selected = select_files(source_dir, folders, files)
    if tree_listing is None:
        raise SourceError("falta el listado del árbol del commit: la verificación es obligatoria (ADR-002, decisión 3)")
    verify_head(source_dir, cfg["commit"])
    verify_batch(source_dir, selected, expected_from_tree(tree_listing, folders, files))
    io = LayerIO(__name__)
    counts: dict[str, int] = {}
    for relative in selected:
        io.ingest(
            source_dir / relative,
            source=source_name(relative),
            origin=f"{cfg['repo_url']}@{cfg['commit']}:{relative}",
            license=cfg["license"],
            synthetic=False,
        )
        folder = Path(relative).parent.as_posix()
        counts[folder] = counts.get(folder, 0) + 1
    return {"commit": cfg["commit"], "files": len(selected), "verified_against_tree": True, "per_folder": counts}


def demo_file(folder: Path, n_patients: int = 400) -> Path:
    """Visitas de pacientes inventados, con los defectos habituales: categorías mezcladas, duplicados y valores imposibles."""
    rng = np.random.default_rng(seed())
    visits = rng.integers(1, 5, n_patients)
    patient = np.repeat(np.arange(n_patients), visits)
    severity = np.repeat(rng.normal(size=n_patients), visits)
    n = len(patient)
    marker = 5 + 1.2 * severity + rng.normal(size=n)
    age = np.repeat(rng.integers(18, 90, n_patients), visits)
    logit = -1.8 + 1.1 * severity + 0.02 * (age - 55)
    df = pd.DataFrame(
        {
            "visit_id": [f"V{i:05d}" for i in range(n)],
            "patient_id": [f"P{p:04d}" for p in patient],
            "visit_date": (pd.Timestamp("2024-01-01") + pd.to_timedelta(rng.integers(0, 700, n), unit="D")).strftime("%Y-%m-%d"),
            "age": age,
            "sex": rng.choice(["F", "M", "female", "Male "], n, p=[0.4, 0.4, 0.1, 0.1]),
            "marker": marker.round(3),
            "readmitted": (rng.random(n) < 1 / (1 + np.exp(-logit))).astype(int),
        }
    )
    df.loc[rng.choice(n, 20, replace=False), "marker"] = np.nan
    df.loc[3, "age"] = 430
    df = pd.concat([df, df.iloc[[10]]], ignore_index=True)
    path = folder / "visits.csv"
    df.to_csv(path, index=False)
    return path


def run_demo() -> dict:
    io = LayerIO(__name__)
    with tempfile.TemporaryDirectory() as folder:
        target = io.ingest(demo_file(Path(folder)), source="clinic_visits", origin="generador demo", license="CC0", synthetic=True)
    return {"file": target.name}


def run() -> dict:
    config = load_config()
    if config["ingestion"]["mode"] == "demo":
        return run_demo()
    cfg = config["sprsound"]
    local = os.environ.get(cfg["local_dir_env"])
    if not local:
        raise SourceError(f"define {cfg['local_dir_env']} con la ruta de la descarga de SPRSound (ver docs/data_pipeline.md)")
    tree_env = cfg.get("tree_listing_env") or "SPRSOUND_TREE_JSON"
    tree_listing = load_tree_listing(os.environ.get(tree_env, ""), tree_env)
    return ingest_sprsound(Path(local), cfg, tree_listing)
