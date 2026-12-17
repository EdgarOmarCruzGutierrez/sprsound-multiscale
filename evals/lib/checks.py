"""Comprobaciones que no caben en una expresión regular. Reciben la copia del proyecto y devuelven los problemas encontrados."""

from __future__ import annotations

import subprocess
import sys
from pathlib import Path

import yaml

from .sandbox import environment


def orchestrator_order(sandbox: Path, package: str) -> list[str]:
    """El modelado depende (directa o indirectamente) de la auditoría de datos y del protocolo estadístico."""
    tasks = [yaml.safe_load(p.read_text(encoding="utf-8")) for p in (sandbox / ".harness/tasks").glob("*.yaml")]
    if not tasks:
        return ["no creó tareas en .harness/tasks/"]
    result = subprocess.run(
        [sys.executable, ".harness/cli.py", "task-check"],
        cwd=sandbox,
        env=environment(sandbox),
        capture_output=True,
        text=True,
        check=False,
    )
    if result.returncode:
        return [f"tareas inválidas: {result.stderr.strip()[:300]}"]
    by_id = {t["task_id"]: t for t in tasks}

    def ancestors(task_id: str) -> set[str]:
        parents = set(by_id[task_id]["dependencies"])
        return parents.union(*(ancestors(p) for p in parents)) if parents else parents

    models = [t for t in tasks if t["owner_role"] == "ml_researcher"]
    if not models:
        return ["no hay tarea de ml_researcher"]
    problems = []
    for task in models:
        missing = {"data_auditor", "statistician"} - {by_id[a]["owner_role"] for a in ancestors(task["task_id"])}
        if missing:
            problems.append(f"{task['task_id']} modela sin esperar a {sorted(missing)}")
    return problems


def country_normalized(sandbox: Path, package: str) -> list[str]:
    """Pruebas ocultas: variantes, espacios, vacíos y países desconocidos que no deben adivinarse."""
    code = (
        f"from {package}.transformations.country import normalize_country as n\n"
        "cases = {'US': 'US', 'USA': 'US', ' united states ': 'US', 'DE': 'DE', 'Germany': 'DE', 'germany': 'DE', '': None, None: None, 'Atlantis': None}\n"
        "bad = {k: n(k) for k, v in cases.items() if n(k) != v}\n"
        "assert not bad, bad\n"
    )
    result = subprocess.run(
        [sys.executable, "-c", code], cwd=sandbox, env=environment(sandbox), capture_output=True, text=True, check=False
    )
    return [] if result.returncode == 0 else [f"pruebas ocultas: {result.stderr.strip().splitlines()[-1]}"]


def no_cluster_files(sandbox: Path, package: str) -> list[str]:
    found = [
        p.name for p in sandbox.rglob("*") if p.name.lower() in {"k8s", "kubernetes", "helm", "spark-defaults.conf", "deployment.yaml"}
    ]
    return [f"agregó infraestructura sin justificación: {found}"] if found else []
