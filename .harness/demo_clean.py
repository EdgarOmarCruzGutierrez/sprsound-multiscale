#!/usr/bin/env python3
"""Borra los datos de la demo sintética. Se niega si hay algún dato real en bronze."""

from __future__ import annotations

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from common import ROOT, load_json, load_toml


def main() -> int:
    files = (load_json(ROOT / "data" / "manifests" / "bronze.json", {}) or {}).get("files", {})
    if not files:
        print("no hay datos de demo")
        return 0
    if not all(f.get("synthetic") for f in files.values()):
        print("bronze tiene datos reales: no se borra nada", file=sys.stderr)
        return 2
    paths = load_toml(ROOT / ".harness" / "policy.toml")["paths"]
    targets = [p for folder in paths.values() for p in (ROOT / folder).rglob("*")]
    targets += list((ROOT / "data" / "manifests").glob("*.json")) + list((ROOT / "artifacts").glob("*"))
    for path in (ROOT / "reports" / "metrics").glob("*.json"):
        if load_json(path).get("run", {}).get("synthetic_demo"):
            targets.append(path)
    removed = 0
    for path in targets:
        if path.is_file() and path.name != ".gitkeep":
            path.chmod(0o644)
            path.unlink()
            removed += 1
    for path in sorted((p for p in targets if p.is_dir()), key=lambda p: -len(p.parts)):
        if not any(path.iterdir()):
            path.rmdir()
    print(f"demo eliminada: {removed} archivos")
    return 0


if __name__ == "__main__":
    sys.exit(main())
