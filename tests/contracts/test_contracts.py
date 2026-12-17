"""Los contratos son ODCS v3.2.0 válidos, el núcleo los entiende y las tablas existentes los cumplen."""

import json
from pathlib import Path

import pandas as pd
import pytest
from jsonschema import Draft201909Validator

from sprsound_multiscale.core.contracts import check, load_contract

ROOT = Path(__file__).resolve().parents[2]
CONTRACTS = sorted((ROOT / "contracts").rglob("*.odcs.yaml"))
SCHEMA = Draft201909Validator(json.loads((ROOT / ".harness/schemas/odcs-v3.2.0.schema.json").read_text(encoding="utf-8")))
FOLDERS = {"silver": "02_silver", "gold": "03_gold"}


def test_each_layer_has_contracts():
    assert {p.parent.name for p in CONTRACTS} == set(FOLDERS)


@pytest.mark.parametrize("path", CONTRACTS, ids=lambda p: f"{p.parent.name}/{p.name}")
def test_contract_follows_the_standard(path):
    contract = load_contract(path)
    errors = [f"{list(e.absolute_path)}: {e.message}" for e in SCHEMA.iter_errors(contract)]
    assert not errors, errors[:3]
    assert contract["schema"][0]["name"] == path.name.removesuffix(".odcs.yaml")


@pytest.mark.parametrize("path", CONTRACTS, ids=lambda p: f"{p.parent.name}/{p.name}")
def test_materialized_table_meets_contract(path):
    folder = ROOT / "data" / FOLDERS[path.parent.name]
    table = folder / path.name.replace(".odcs.yaml", ".parquet")
    if not table.is_file():
        pytest.skip("la tabla todavía no existe: make pipeline")
    report = check(pd.read_parquet(table), load_contract(path), resolve=lambda t: pd.read_parquet(folder / f"{t}.parquet"))
    assert not report.table_errors
    assert not report.bad_rows.any(), report.row_errors[report.bad_rows].head(3).tolist()
