"""Procedencia de resultados: ninguna métrica sin commit, datos, protocolo, comando y semilla."""

from __future__ import annotations

import hashlib
import json
import platform
import subprocess
import sys
from datetime import UTC, datetime
from importlib.metadata import PackageNotFoundError, version
from pathlib import Path

import joblib

from .holdout import is_demo
from .layers import manifest, sha256
from .project import project, root, seed

TRACKED = ("pandas", "numpy", "scikit-learn", "pyarrow")


def _git(*args: str) -> str | None:
    result = subprocess.run(["git", *args], cwd=root(), capture_output=True, text=True, check=False)
    return result.stdout.strip() if result.returncode == 0 else None


def _digest(data) -> str:
    raw = json.dumps(data, sort_keys=True, ensure_ascii=False, separators=(",", ":"))
    return hashlib.sha256(raw.encode()).hexdigest()


def _versions() -> dict:
    found = {"python": platform.python_version()}
    for name in TRACKED:
        try:
            found[name] = version(name)
        except PackageNotFoundError:
            continue
    return found


def provenance() -> dict:
    plan = root() / "docs" / "statistical_plan.md"
    tables = {k: v["sha256"] for k, v in manifest("tables")["files"].items()}
    return {
        "at": datetime.now(UTC).isoformat(timespec="seconds"),
        "command": " ".join([Path(sys.argv[0]).name, *sys.argv[1:]]),
        "commit": _git("rev-parse", "HEAD") or "sin commit",
        "dirty": _git("status", "--porcelain", "--", "src", "config", "contracts", "project.toml") != "",  # sin git también cuenta
        "data_sha256": _digest(tables),
        "protocol_sha256": _digest({"evaluation": project()["evaluation"], "plan": sha256(plan) if plan.is_file() else None}),
        "seed": seed(),
        "versions": _versions(),
        "synthetic_demo": is_demo(),
    }


def write_metrics(name: str, metrics: dict) -> dict:
    """Escribe reports/metrics/<name>.json. `synthetic_demo: true` indica que no es un resultado real."""
    path = root() / "reports" / "metrics" / f"{name}.json"
    path.parent.mkdir(parents=True, exist_ok=True)
    record = {"metrics": metrics, "run": provenance()}
    path.write_text(json.dumps(record, ensure_ascii=False, indent=2, default=float) + "\n", encoding="utf-8")
    return record


def save_model(name: str, model) -> Path:
    path = root() / "artifacts" / f"{name}.joblib"
    path.parent.mkdir(exist_ok=True)
    joblib.dump(model, path)
    path.with_suffix(".json").write_text(json.dumps({"sha256": sha256(path), "run": provenance()}, indent=2), encoding="utf-8")
    return path


def load_model(name: str):
    """Carga un modelo propio. joblib ejecuta código al cargar: por eso se comprueba el hash registrado."""
    path = root() / "artifacts" / f"{name}.joblib"
    expected = json.loads(path.with_suffix(".json").read_text(encoding="utf-8"))["sha256"]
    if sha256(path) != expected:
        raise OSError(f"{path.name} no coincide con su hash registrado")
    return joblib.load(path)


def _report_name(name: str) -> str:
    """Un nombre simple, sin carpetas: evita escribir o leer fuera de reports/."""
    if not name or Path(name).name != name or name in {".", ".."}:
        raise ValueError(f"nombre inválido '{name}': usa un nombre simple, sin carpetas")
    return name


def read_metrics(name: str) -> dict:
    """Lee reports/metrics/<name>.json escrito por write_metrics. Devuelve {"metrics": ..., "run": ...}."""
    path = root() / "reports" / "metrics" / f"{_report_name(name)}.json"
    if not path.is_file():
        raise FileNotFoundError(f"reports/metrics/{name}.json no existe; ejecuta antes la etapa que lo escribe")
    record = json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(record, dict) or not {"metrics", "run"} <= record.keys():
        raise ValueError(f"reports/metrics/{name}.json no tiene 'metrics' y 'run': no lo escribió write_metrics")
    return {"metrics": record["metrics"], "run": record["run"]}


def save_figure(name: str, fig) -> Path:
    """Guarda reports/figures/<name>.png y, al lado, <name>.json con su hash y procedencia.

    `fig` es cualquier objeto con `savefig(path, format=...)` (por ejemplo, una figura de matplotlib); este módulo no
    importa matplotlib.
    """
    if not callable(getattr(fig, "savefig", None)):
        raise TypeError(f"save_figure espera un objeto con método savefig y recibió {type(fig).__name__}")
    path = root() / "reports" / "figures" / f"{_report_name(name)}.png"
    path.parent.mkdir(parents=True, exist_ok=True)
    fig.savefig(path, format="png")
    if not path.is_file():
        raise OSError(f"savefig no creó {path.name}")
    path.with_suffix(".json").write_text(json.dumps({"sha256": sha256(path), "run": provenance()}, indent=2), encoding="utf-8")
    return path
