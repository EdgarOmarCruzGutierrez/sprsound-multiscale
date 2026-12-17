"""Carpeta temporal con la configuración real del proyecto: las pruebas nunca tocan data/ ni reports/."""

import shutil
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]


@pytest.fixture
def sandbox(tmp_path, monkeypatch):
    for name in ("project.toml", ".harness/policy.toml", ".harness/archetype.toml", "docs/statistical_plan.md"):
        (tmp_path / name).parent.mkdir(parents=True, exist_ok=True)
        shutil.copy(ROOT / name, tmp_path / name)
    for folder in ("contracts", "config"):
        shutil.copytree(ROOT / folder, tmp_path / folder)
    monkeypatch.setenv("DS_PROJECT_ROOT", str(tmp_path))
    return tmp_path


@pytest.fixture
def approved(sandbox):
    """La misma carpeta con G3 aprobada: permite probar la evaluación final aunque los datos ya no sean de demo."""
    (sandbox / ".harness/gates.json").write_text('{"approved": {"G3": {}}}', encoding="utf-8")
    return sandbox
