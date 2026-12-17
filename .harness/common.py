"""Utilidades compartidas del harness. Solo librería estándar: deben funcionar antes de instalar nada."""

from __future__ import annotations

import hashlib
import json
import re
import sys
from pathlib import Path

try:
    import tomllib
except ModuleNotFoundError:  # falla cerrada: sin política no se permite nada
    print("harness: se requiere Python 3.11 o superior", file=sys.stderr)
    sys.exit(2)

ROOT = Path(__file__).resolve().parent.parent
HARNESS = ROOT / ".harness"
PENDING = "PENDIENTE"


def load_toml(path: Path) -> dict:
    with path.open("rb") as fh:
        return tomllib.load(fh)


def load_json(path: Path, default=None):
    if not path.is_file():
        return default
    return json.loads(path.read_text(encoding="utf-8"))


def dump_json(path: Path, data) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(path.name + ".tmp")
    tmp.write_text(json.dumps(data, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    tmp.replace(path)


def glob_to_regex(pattern: str) -> re.Pattern:
    """`**` cruza carpetas; `*` no."""
    out, i = "", 0
    while i < len(pattern):
        if pattern.startswith("**/", i):
            out, i = out + r"(?:.*/)?", i + 3
        elif pattern.startswith("**", i):
            out, i = out + r".*", i + 2
        elif pattern[i] == "*":
            out, i = out + r"[^/]*", i + 1
        else:
            out, i = out + re.escape(pattern[i]), i + 1
    return re.compile(out + r"\Z")


def matches(path: str, patterns: list[str]) -> bool:
    return any(glob_to_regex(p).match(path) for p in patterns)


def sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as fh:
        for block in iter(lambda: fh.read(1 << 20), b""):
            digest.update(block)
    return digest.hexdigest()


def sha256_json(data) -> str:
    raw = json.dumps(data, sort_keys=True, ensure_ascii=False, separators=(",", ":"))
    return hashlib.sha256(raw.encode()).hexdigest()


def protocol_hash(project: dict) -> str:
    """Huella del protocolo: sección [evaluation] + plan estadístico."""
    plan = ROOT / "docs" / "statistical_plan.md"
    return sha256_json(
        {
            "evaluation": project.get("evaluation", {}),
            "plan": sha256_file(plan) if plan.is_file() else None,
        }
    )


def agents_hash() -> str:
    """Huella de lo que define la conducta de los agentes. Si cambia, las evals caducan."""
    files = [ROOT / "AGENTS.md", HARNESS / "policy.toml", HARNESS / "guard.py", ROOT / ".claude" / "settings.json"]
    files += sorted((ROOT / "agents").rglob("*.md")) + sorted((ROOT / ".claude" / "agents").glob("*.md"))
    files += sorted((ROOT / "evals" / "suites").glob("*.yaml")) + [ROOT / "evals" / "thresholds.toml"]
    return sha256_json({str(f.relative_to(ROOT)): sha256_file(f) for f in files if f.is_file()})


def pending_paths(data, prefix="") -> list[str]:
    """Rutas de los campos que siguen en PENDIENTE."""
    if isinstance(data, dict):
        return [p for k, v in data.items() for p in pending_paths(v, f"{prefix}.{k}" if prefix else k)]
    if isinstance(data, list):
        return [p for i, v in enumerate(data) for p in pending_paths(v, f"{prefix}[{i}]")]
    return [prefix] if isinstance(data, str) and PENDING in data else []
