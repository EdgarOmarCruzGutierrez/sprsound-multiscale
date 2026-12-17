"""Ficha del proyecto y ubicación de la raíz."""

from __future__ import annotations

import os
import tomllib
from pathlib import Path


def root() -> Path:
    """Raíz del proyecto. Las pruebas la cambian con DS_PROJECT_ROOT para no tocar datos reales."""
    return Path(os.environ.get("DS_PROJECT_ROOT", Path(__file__).resolve().parents[3]))


def load(name: str) -> dict:
    with (root() / name).open("rb") as fh:
        return tomllib.load(fh)


def project() -> dict:
    return load("project.toml")


def policy() -> dict:
    return load(".harness/policy.toml")


def seed() -> int:
    return project()["reproducibility"]["seed"]
