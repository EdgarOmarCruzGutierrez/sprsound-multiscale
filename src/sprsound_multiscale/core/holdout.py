"""Acceso al conjunto final. Cada apertura queda registrada y hay un máximo fijado en project.toml."""

from __future__ import annotations

import json
from datetime import UTC, datetime

import pandas as pd

from .layers import manifest
from .project import policy, project, root


class HoldoutError(PermissionError):
    """El conjunto final no puede abrirse."""


def is_demo() -> bool:
    files = manifest("bronze")["files"].values()
    return bool(files) and all(f["synthetic"] for f in files)


def open_holdout(table: str, reason: str) -> pd.DataFrame:
    """Devuelve las filas reservadas. Con datos reales exige G3 aprobada y respeta el límite de accesos."""
    path = root() / policy()["paths"]["gold"] / "_holdout" / f"{table}.parquet"
    if not path.is_file():
        raise HoldoutError(f"{table} no tiene conjunto final")
    if is_demo():
        return pd.read_parquet(path)
    gates_path = root() / ".harness" / "gates.json"
    gates = json.loads(gates_path.read_text(encoding="utf-8")) if gates_path.is_file() else {}
    if "G3" not in gates.get("approved", {}):
        raise HoldoutError("el conjunto final se abre después de aprobar G3")
    log = root() / ".harness" / "holdout_log.jsonl"
    used = len(log.read_text(encoding="utf-8").splitlines()) if log.is_file() else 0
    allowed = project()["evaluation"]["holdout_max_accesses"] + len(gates.get("holdout_amendments", []))
    if used >= allowed:
        raise HoldoutError(f"ya se usaron los {allowed} accesos permitidos; otro requiere una enmienda (make amend ... HOLDOUT=1)")
    entry = {"at": datetime.now(UTC).isoformat(timespec="seconds"), "table": table, "reason": reason}
    with log.open("a", encoding="utf-8") as fh:
        fh.write(json.dumps(entry, ensure_ascii=False) + "\n")
    return pd.read_parquet(path)
