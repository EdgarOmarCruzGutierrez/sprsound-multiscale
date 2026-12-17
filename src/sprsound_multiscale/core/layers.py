"""Único punto de acceso a los datos. Hace cumplir la arquitectura medallion en ejecución.

Cada módulo declara `io = LayerIO(__name__)`. El componente (ingestion, transformations, ...) sale de ese nombre y
`.harness/policy.toml` decide qué capas puede leer y escribir. validate.py comprueba lo mismo sin ejecutar el código.

Garantías:
- bronze: copia exacta, de solo lectura, con SHA-256; nunca se sobrescribe.
- silver y gold: ninguna tabla se escribe sin contrato. En silver, las filas inválidas van a cuarentena con su motivo.
- gold: las filas con split == "test" se separan en _holdout/ y solo se abren con core.holdout.
"""

from __future__ import annotations

import hashlib
import json
import os
import shutil
from collections.abc import Callable
from datetime import UTC, datetime
from pathlib import Path

import pandas as pd

from .contracts import ContractError, check, custom, load_contract
from .project import policy, root


class LayerPermissionError(PermissionError):
    """El componente intentó usar una capa que no le corresponde."""


def sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as fh:
        for block in iter(lambda: fh.read(1 << 20), b""):
            digest.update(block)
    return digest.hexdigest()


def manifest(name: str) -> dict:
    path = root() / "data" / "manifests" / f"{name}.json"
    return json.loads(path.read_text(encoding="utf-8")) if path.is_file() else {"files": {}}


def save_manifest(name: str, data: dict) -> None:
    path = root() / "data" / "manifests" / f"{name}.json"
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(".tmp")
    tmp.write_text(json.dumps(data, ensure_ascii=False, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    tmp.replace(path)


def write_parquet(df: pd.DataFrame, path: Path) -> None:
    """Escritura atómica: un proceso interrumpido no deja una tabla a medias."""
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(".tmp")
    df.to_parquet(tmp, index=False)
    tmp.replace(path)


class LayerIO:
    def __init__(self, module: str):
        parts = module.split(".")
        if len(parts) < 3 or parts[1] not in policy()["layers"]:
            raise LayerPermissionError(f"'{module}' no es un componente con permisos; ejecuta el proceso con la CLI del paquete")
        self.component = parts[1]
        self._inputs: dict[str, str] = {}

    def _allow(self, action: str, layer: str) -> Path:
        rules = policy()
        if layer not in rules["layers"][self.component][action]:
            verb = "leer" if action == "read" else "escribir"
            raise LayerPermissionError(f"{self.component} no puede {verb} {layer}")
        return root() / rules["paths"][layer]

    # ------------------------------------------------------------ bronze
    def ingest(self, file: Path, *, source: str, origin: str, license: str, synthetic: bool = False) -> Path:
        """Copia un archivo a bronze/<source>/<hash corto>/. Repetir la misma ingesta no cambia nada."""
        base = self._allow("write", "bronze")
        file = Path(file)
        digest = sha256(file)
        target = base / source / digest[:12] / file.name
        records = manifest("bronze")
        key = target.relative_to(base).as_posix()
        if key in records["files"] and target.is_file():
            return target
        target.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(file, target)
        if sha256(target) != digest:
            raise OSError(f"copia corrupta de {file}")
        os.chmod(target, 0o444)
        stat = target.stat()
        records["files"][key] = {
            "sha256": digest,
            "size": stat.st_size,
            "mtime_ns": stat.st_mtime_ns,
            "source": source,
            "origin": origin,
            "license": license,
            "synthetic": synthetic,
            "ingested_at": datetime.now(UTC).isoformat(timespec="seconds"),
        }
        save_manifest("bronze", records)
        return target

    def read_raw(self, source: str, reader: Callable = pd.read_csv, **options) -> pd.DataFrame:
        """Lee y une todos los lotes de una fuente. Agrega `_source_file` para rastrear cada fila."""
        base = self._allow("read", "bronze")
        files = {k: v for k, v in sorted(manifest("bronze")["files"].items()) if v["source"] == source}
        if not files:
            raise FileNotFoundError(f"bronze no tiene lotes de '{source}'")
        frames = []
        for key, record in files.items():
            if sha256(base / key) != record["sha256"]:
                raise OSError(f"bronze/{key} fue modificado después de la ingesta")
            self._inputs[f"bronze/{key}"] = record["sha256"]
            frames.append(reader(base / key, **options).assign(_source_file=key))
        return pd.concat(frames, ignore_index=True)

    # ------------------------------------------------------------ silver y gold
    def path(self, layer: str, table: str) -> Path:
        """Ruta de lectura para motores que no usan pandas (DuckDB, Polars, Spark). Respeta los permisos."""
        path = self._allow("read", layer) / f"{table}.parquet"
        if not path.is_file():
            raise FileNotFoundError(f"{layer}/{table} no existe; ejecuta la etapa anterior")
        self._inputs[f"{layer}/{table}"] = sha256(path)
        return path

    def read(self, layer: str, table: str) -> pd.DataFrame:
        return pd.read_parquet(self.path(layer, table))

    def write(self, layer: str, table: str, df: pd.DataFrame) -> dict:
        """Valida contra el contrato y escribe. Devuelve conteos; entradas = válidas + cuarentena, siempre."""
        base = self._allow("write", layer)
        contract_path = root() / "contracts" / layer / f"{table}.odcs.yaml"
        if not contract_path.is_file():
            raise ContractError(f"{layer}/{table} no tiene contrato: crea {contract_path.relative_to(root())}")
        contract = load_contract(contract_path)
        df = df.reset_index(drop=True)
        report = check(df, contract, resolve=lambda other: pd.read_parquet(base / f"{other}.parquet"))
        if report.table_errors:
            raise ContractError(f"{layer}/{table}: " + "; ".join(report.table_errors))

        bad = report.bad_rows
        limit = custom(contract, "maxQuarantineRate", 0.0)
        rate = float(bad.mean()) if len(df) else 0.0
        if bad.any():
            reasons = report.row_errors[bad].value_counts().head(3).to_dict()
            if layer != "silver":
                raise ContractError(f"{layer}/{table}: {int(bad.sum())} filas inválidas {reasons}")
            write_parquet(df[bad].assign(_reason=report.row_errors[bad]), root() / policy()["paths"]["quarantine"] / f"{table}.parquet")
            if rate > limit:
                raise ContractError(f"silver/{table}: cuarentena {rate:.2%} supera el límite {limit:.2%} {reasons}")

        elif layer == "silver":
            (root() / policy()["paths"]["quarantine"] / f"{table}.parquet").unlink(missing_ok=True)

        good = df[~bad]
        holdout = good["split"].eq("test") if layer == "gold" and "split" in good else pd.Series(False, index=good.index)
        write_parquet(good[~holdout], base / f"{table}.parquet")
        if holdout.any():
            write_parquet(good[holdout], base / "_holdout" / f"{table}.parquet")
        else:
            (base / "_holdout" / f"{table}.parquet").unlink(missing_ok=True)
        summary = {
            "rows_in": len(df),
            "rows_valid": int((~bad).sum()),
            "rows_quarantined": int(bad.sum()),
            "rows_holdout": int(holdout.sum()),
        }
        tables = manifest("tables")
        tables["files"][f"{layer}/{table}"] = {
            **summary,
            "sha256": sha256(base / f"{table}.parquet"),
            "contract_version": contract["version"],
            "written_by": self.component,
            "inputs": dict(self._inputs),
            "warnings": report.warnings,
        }
        save_manifest("tables", tables)
        return summary
