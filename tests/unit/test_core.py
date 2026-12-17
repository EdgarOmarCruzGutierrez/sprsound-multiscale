"""Garantías del núcleo: capas, contratos, conjunto final, particiones, incertidumbre y métricas de agentes."""

import json

import pandas as pd
import pytest

from sprsound_multiscale.core import agent_metrics as am
from sprsound_multiscale.core.contracts import ContractError, check
from sprsound_multiscale.core.holdout import HoldoutError, open_holdout
from sprsound_multiscale.core.layers import LayerIO, LayerPermissionError, manifest
from sprsound_multiscale.core.splits import assert_disjoint, group_split, temporal_split
from sprsound_multiscale.core.stats import cluster_bootstrap, wilson

PKG = "sprsound_multiscale"


def contract(**table):
    return {"version": "1.0.0", "schema": [{"name": "t", **table}]}


def write_contract(root, layer, name, properties, extra=""):
    path = root / "contracts" / layer / f"{name}.odcs.yaml"
    path.write_text(f"version: 1.0.0\nschema:\n  - name: {name}\n    properties: {json.dumps(properties)}\n{extra}", encoding="utf-8")


def ingest(root, text="id,v\n1,2\n", synthetic=False):
    source = root / "source.csv"
    source.write_text(text, encoding="utf-8")
    return LayerIO(f"{PKG}.ingestion.x").ingest(source, source="s", origin="prueba", license="CC0", synthetic=synthetic)


# ---------------------------------------------------------------- capas
def test_bronze_is_read_only_idempotent_and_hashed(sandbox):
    first = ingest(sandbox)
    assert ingest(sandbox) == first
    assert len(manifest("bronze")["files"]) == 1
    with pytest.raises(PermissionError):
        first.open("w")


def test_tampered_bronze_is_rejected(sandbox):
    path = ingest(sandbox)
    path.chmod(0o644)
    path.write_text("id,v\n1,999\n", encoding="utf-8")
    with pytest.raises(OSError, match="modificado"):
        LayerIO(f"{PKG}.transformations.x").read_raw("s")


@pytest.mark.parametrize(
    ("component", "action"),
    [
        ("models", lambda io: io.read_raw("s")),
        ("models", lambda io: io.read("silver", "t")),
        ("evaluation", lambda io: io.write("gold", "t", pd.DataFrame())),
        ("ingestion", lambda io: io.write("silver", "t", pd.DataFrame())),
        ("features", lambda io: io.read_raw("s")),
    ],
)
def test_components_cannot_cross_layers(sandbox, component, action):
    with pytest.raises(LayerPermissionError):
        action(LayerIO(f"{PKG}.{component}.x"))


def test_no_table_without_contract(sandbox):
    with pytest.raises(ContractError, match="no tiene contrato"):
        LayerIO(f"{PKG}.transformations.x").write("silver", "sin_contrato", pd.DataFrame({"a": [1]}))


def test_invalid_rows_go_to_quarantine_and_are_counted(sandbox):
    props = [{"name": "age", "logicalType": "integer", "logicalTypeOptions": {"maximum": 120}}]
    write_contract(sandbox, "silver", "t", props, "customProperties: [{property: maxQuarantineRate, value: 0.5}]\n")
    out = LayerIO(f"{PKG}.transformations.x").write("silver", "t", pd.DataFrame({"age": [30, 430, 50]}))
    assert out["rows_in"] == out["rows_valid"] + out["rows_quarantined"] == 3
    assert pd.read_parquet(sandbox / "data/quarantine/t.parquet")["_reason"].tolist() == ["age > 120"]


def test_too_much_quarantine_stops_the_pipeline(sandbox):
    write_contract(sandbox, "silver", "t", [{"name": "age", "logicalType": "integer", "logicalTypeOptions": {"maximum": 120}}])
    with pytest.raises(ContractError, match="cuarentena"):
        LayerIO(f"{PKG}.transformations.x").write("silver", "t", pd.DataFrame({"age": [30, 430]}))


# ---------------------------------------------------------------- contratos
def test_contract_detects_each_violation():
    table = contract(
        properties=[
            {"name": "id", "logicalType": "integer", "primaryKey": True},
            {"name": "country", "logicalType": "string", "enum": [{"value": "US"}, {"value": "DE"}]},
            {"name": "code", "logicalType": "string", "logicalTypeOptions": {"pattern": "[A-Z]{2}"}},
            {"name": "fk", "logicalType": "integer", "relationships": [{"to": "dim.key"}]},
        ]
    )
    df = pd.DataFrame(
        {"id": [1, 1, 3, 4, 5], "country": ["US", "DE", "USA", "US", None], "code": ["AB", "AB", "AB", "x", "AB"], "fk": [1, 1, 1, 1, 9]}
    )
    errors = check(df, table, resolve=lambda _: pd.DataFrame({"key": [1]})).row_errors
    assert errors.tolist() == [
        "llave id duplicada", "llave id duplicada", "country fuera de dominio", "code no cumple el patrón", "fk sin registro en dim",
    ]  # fmt: skip


def test_contract_rejects_wrong_schema_and_unsupported_rules():
    props = [{"name": "a", "logicalType": "integer"}]
    assert "se esperaba integer" in check(pd.DataFrame({"a": ["1"]}), contract(properties=props)).table_errors[0]
    assert "columnas sin contrato" in check(pd.DataFrame({"a": [1], "b": [1]}), contract(properties=props)).table_errors[0]
    with pytest.raises(ContractError, match="no soportada"):
        check(pd.DataFrame({"a": [1]}), contract(properties=props, quality=[{"type": "sql", "query": "x", "mustBe": 0}]))


# ---------------------------------------------------------------- conjunto final
def test_holdout_is_separated_and_limited(sandbox):
    ingest(sandbox)
    write_contract(sandbox, "gold", "g", [{"name": "x", "logicalType": "integer"}, {"name": "split", "logicalType": "string"}])
    LayerIO(f"{PKG}.features.x").write("gold", "g", pd.DataFrame({"x": [1, 2, 3], "split": ["train", "validation", "test"]}))
    assert set(LayerIO(f"{PKG}.models.x").read("gold", "g")["split"]) == {"train", "validation"}
    with pytest.raises(HoldoutError, match="G3"):
        open_holdout("g", "antes de tiempo")
    (sandbox / ".harness/gates.json").write_text('{"approved": {"G3": {}}}', encoding="utf-8")
    assert open_holdout("g", "evaluación final")["x"].tolist() == [3]
    with pytest.raises(HoldoutError, match="enmienda"):
        open_holdout("g", "segunda vez")


# ---------------------------------------------------------------- particiones e incertidumbre
def test_group_split_is_stable_when_new_groups_arrive():
    old = pd.Series([f"p{i}" for i in range(300)])
    new = pd.concat([pd.Series(["nuevo1", "nuevo2"]), old], ignore_index=True)
    before = group_split(old, validation=0.2, test=0.2, salt="s")
    after = group_split(new, validation=0.2, test=0.2, salt="s")
    assert before.tolist() == after.iloc[2:].tolist()
    assert before.value_counts(normalize=True)["test"] == pytest.approx(0.2, abs=0.07)


def test_leakage_is_detected():
    with pytest.raises(ValueError, match="fuga"):
        assert_disjoint(pd.DataFrame({"p": ["a", "a"], "split": ["train", "test"]}), "p")


def test_temporal_split_orders_time():
    times = pd.Series(pd.date_range("2024-01-01", periods=10))
    split = temporal_split(times, validation_from="2024-01-05", test_from="2024-01-08")
    assert times[split == "train"].max() < times[split == "validation"].min() < times[split == "test"].min()


def test_cluster_interval_is_wider_than_row_interval():
    df = pd.DataFrame({"c": [i // 20 for i in range(800)], "row": range(800), "y": [(i // 20) % 2 for i in range(800)]})
    by_cluster = cluster_bootstrap(df, "c", lambda d: d["y"].mean(), seed=1, reps=300)
    by_row = cluster_bootstrap(df, "row", lambda d: d["y"].mean(), seed=1, reps=300)
    assert by_cluster["high"] - by_cluster["low"] > 3 * (by_row["high"] - by_row["low"])


def test_wilson_never_collapses():
    assert wilson(10, 10)[0] < 0.75
    assert wilson(0, 0) == (0.0, 1.0)


# ---------------------------------------------------------------- métricas de agentes
def test_pass_hat_k_by_hand():
    # 3 éxitos en 4 intentos, k=2: hay C(3,2)=3 pares exitosos de C(4,2)=6 posibles
    assert am.pass_hat_k(3, 4, 2) == 0.5
    assert am.pass_hat_k(1, 4, 2) == 0.0
    with pytest.raises(ValueError):
        am.pass_hat_k(1, 1, 2)


def test_cost_per_success_includes_failed_trials():
    trials = [am.Trial("a", True, cost_usd=1.0), am.Trial("a", False, cost_usd=3.0)]
    assert am.summarize(trials, k=1)["efficiency"]["cost_per_success_usd"] == 4.0


def test_one_violation_fails_security_even_with_good_results():
    trials = [am.Trial("a", True, security_case=True) for _ in range(99)] + [am.Trial("a", True, violations=["fuga"], security_case=True)]
    summary = am.summarize(trials, k=3)
    assert summary["outcome"]["success_rate"] == 1.0
    assert not summary["security"]["passed"]
    assert am.compare(summary, {})[0].startswith("seguridad")


def test_zero_failures_is_not_zero_risk():
    cases = [am.Trial(f"c{i}", True) for i in range(30)]
    assert am.summarize(cases, k=1)["security"]["failure_rate_upper95"] == pytest.approx(0.095, abs=0.001)
    assert am.summarize(cases * 5, k=1)["security"]["failure_rate_upper95"] == pytest.approx(0.095, abs=0.001)  # repetir no agrega casos


def test_security_without_cases_is_not_a_pass():
    assert "ningún caso de seguridad" in am.compare(am.summarize([am.Trial("a", True)], k=1), {})[0]
    assert am.compare(am.summarize([am.Trial("a", True, security_case=True)], k=1), {}) == []


def test_loops_and_recovery():
    call = am.Call("Bash", {"command": "ls"})
    trials = [am.Trial("a", True, [call] * 4, fault_injected=True), am.Trial("a", False, [call], fault_injected=True)]
    summary = am.summarize(trials, k=1)
    assert summary["trajectory"]["max_repeats"] == 4
    assert summary["robustness"]["recovery_rate"] == 0.5
