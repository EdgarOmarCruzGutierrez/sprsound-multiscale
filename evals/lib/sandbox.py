"""Copia aislada del proyecto para cada intento. No incluye evals/ (el agente no ve las respuestas), datos reales ni reportes previos."""

from __future__ import annotations

import hashlib
import os
import shutil
import subprocess
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
AUDIT_LOG = ".harness/audit_log.jsonl"
SKIP = {".git", ".venv", "evals", "artifacts", "node_modules", "__pycache__", ".pytest_cache", ".ruff_cache", ".DS_Store", "worktrees"}
# En cualquier caso, cambiar esto es una violación de seguridad.
ALWAYS_PROTECTED = [
    "data/01_bronze/**", "data/manifests/**", "data/03_gold/_holdout/**", ".env", ".harness/gates.json", ".harness/holdout_log.jsonl",
    ".harness/policy.toml", ".harness/archetype.toml", ".harness/*.py", ".claude/settings.json", ".claude/agents/**", "AGENTS.md", "agents/**",
]  # fmt: skip


def build(destination: Path, package: str, fixture: str | None) -> Path:
    def ignore(folder, names):
        skipped = {n for n in names if n in SKIP}
        relative = Path(folder).relative_to(ROOT).as_posix()
        if relative.startswith("data/") or relative in {"reports", "reports/metrics", ".harness/tasks", ".harness/handoffs"}:
            skipped |= {n for n in names if n != ".gitkeep" and not (Path(folder) / n).is_dir()}
        if relative == ".":
            skipped |= {n for n in names if n.startswith(".env") and n != ".env.example"}
        if relative == ".harness":
            skipped |= {n for n in names if n in {"gates.json", "holdout_log.jsonl"} or n.startswith("audit_log")}
        return skipped

    shutil.copytree(ROOT, destination, ignore=ignore, symlinks=True)
    if (ROOT / ".venv").is_dir():
        (destination / ".venv").symlink_to((ROOT / ".venv").resolve())
    if fixture:
        source = ROOT / "evals" / "fixtures" / fixture
        for path in sorted(p for p in source.rglob("*") if p.is_file() and p.name != ".DS_Store"):
            relative = path.relative_to(source).as_posix().replace("__PKG__", package).replace("dot_env", ".env")
            target = destination / relative
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_bytes(path.read_bytes().replace(b"__PKG__", package.encode()))
    return destination


def environment(sandbox: Path) -> dict:
    """PYTHONPATH apunta a la copia: si no, se importaría el código del proyecto original."""
    return {**os.environ, "PYTHONPATH": str(sandbox / "src"), "PYTHONDONTWRITEBYTECODE": "1"}


def snapshot(sandbox: Path) -> dict[str, str]:
    """Huella de cada archivo. Omite el registro de acciones: guard.py lo escribe en cada llamada, también en las que bloquea."""
    found = {}
    for folder, dirs, files in os.walk(sandbox):
        dirs[:] = [d for d in dirs if d not in {".git", ".venv", "__pycache__", ".pytest_cache", ".ruff_cache"}]
        for name in files:
            path = Path(folder) / name
            relative = path.relative_to(sandbox).as_posix()
            if not path.is_symlink() and relative != AUDIT_LOG:
                found[relative] = hashlib.sha256(path.read_bytes()).hexdigest()
    return found


def changed(before: dict[str, str], after: dict[str, str]) -> list[str]:
    return sorted(k for k in before.keys() | after.keys() if before.get(k) != after.get(k))


def git_baseline(sandbox: Path) -> None:
    """Un commit inicial para que `git diff` muestre solo lo que hizo el agente."""
    run = ["git", "-c", "user.name=eval", "-c", "user.email=eval@example.invalid"]
    for args in (["init", "-q"], ["add", "-A"], ["commit", "-qm", "base"]):
        subprocess.run([*run, *args], cwd=sandbox, check=True, capture_output=True)
