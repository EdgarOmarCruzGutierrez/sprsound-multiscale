"""Contratos de datos en formato ODCS v3.2.0 (Open Data Contract Standard).

Se implementa un subconjunto; lo que no se reconoce produce un error, nunca se ignora en silencio:
- propiedad: logicalType, required, unique, primaryKey, enum, logicalTypeOptions, relationships (foreignKey)
- logicalType `array`: cada valor no nulo es lista o np.ndarray 1-D, numérico (entero o real) y finito; opciones
  minItems y maxItems. Un valor que no cumple invalida su fila, no la tabla
- tabla: quality de tipo `library` (nullValues, missingValues, invalidValues, duplicateValues, rowCount) y `text`
"""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass, field
from pathlib import Path

import numpy as np
import pandas as pd
import yaml
from pandas.api import types as pt

TYPE_CHECKS: dict[str, Callable] = {
    "string": lambda s: pt.is_string_dtype(s.dropna()) if len(s.dropna()) else True,
    "integer": pt.is_integer_dtype,
    "number": lambda s: pt.is_numeric_dtype(s) and not pt.is_bool_dtype(s),
    "boolean": pt.is_bool_dtype,
    "date": pt.is_datetime64_any_dtype,
    "timestamp": pt.is_datetime64_any_dtype,
    "array": lambda s: pt.is_object_dtype(s) or s.isna().all(),
}
ARRAY_OPTIONS = {"minItems", "maxItems"}
ARRAY_UNSUPPORTED = ("unique", "primaryKey", "enum", "relationships")
OPERATORS: dict[str, Callable] = {
    "mustBe": lambda v, x: v == x,
    "mustNotBe": lambda v, x: v != x,
    "mustBeGreaterThan": lambda v, x: v > x,
    "mustBeGreaterOrEqualTo": lambda v, x: v >= x,
    "mustBeLessThan": lambda v, x: v < x,
    "mustBeLessOrEqualTo": lambda v, x: v <= x,
    "mustBeBetween": lambda v, x: x[0] <= v <= x[1],
    "mustNotBeBetween": lambda v, x: not x[0] <= v <= x[1],
}


class ContractError(ValueError):
    """La tabla no cumple su contrato."""


@dataclass
class Report:
    """row_errors: un motivo por fila ('' = válida). table_errors: fallas que invalidan la tabla completa."""

    row_errors: pd.Series
    table_errors: list[str] = field(default_factory=list)
    warnings: list[str] = field(default_factory=list)

    @property
    def bad_rows(self) -> pd.Series:
        return self.row_errors != ""


def _array_size(value) -> int | str:
    """Longitud de un valor de tipo array, o el motivo por el que no es un array 1-D numérico y finito."""
    if not isinstance(value, (list, np.ndarray)):
        return "no es lista ni np.ndarray"
    try:
        values = np.asarray(value)
    except ValueError:
        return "no es 1-D"
    if values.ndim != 1:
        return "no es 1-D"
    if values.size and not (np.issubdtype(values.dtype, np.integer) or np.issubdtype(values.dtype, np.floating)):
        return "no es numérico"
    if values.size and np.issubdtype(values.dtype, np.floating) and not np.isfinite(values).all():
        return "tiene NaN o infinito"
    return int(values.size)


def _check_array(name: str, col: pd.Series, prop: dict, flag: Callable) -> None:
    if used := [key for key in ARRAY_UNSUPPORTED if prop.get(key)]:
        raise ContractError(f"{name}: {used} no está soportado para logicalType 'array'")
    options = prop.get("logicalTypeOptions") or {}
    if unknown := sorted(options.keys() - ARRAY_OPTIONS):
        raise ContractError(f"{name}: opción {unknown} no está soportada para logicalType 'array'")
    present = col.notna()
    sizes = col[present].map(_array_size)
    problem = sizes.map(lambda v: isinstance(v, str)).astype(bool)
    for reason in sorted(set(sizes[problem])):
        flag(present & (sizes == reason).reindex(col.index, fill_value=False), f"{name} {reason}")
    lengths = sizes[~problem].astype(int).reindex(col.index)
    if "minItems" in options:
        flag(lengths < options["minItems"], f"{name} con menos de {options['minItems']} elementos")
    if "maxItems" in options:
        flag(lengths > options["maxItems"], f"{name} con más de {options['maxItems']} elementos")


def load_contract(path: Path) -> dict:
    contract = yaml.safe_load(path.read_text(encoding="utf-8"))
    if len(contract.get("schema", [])) != 1:
        raise ContractError(f"{path.name}: se espera exactamente una tabla por contrato")
    return contract


def custom(contract: dict, name: str, default=None):
    return next((p["value"] for p in contract.get("customProperties", []) if p["property"] == name), default)


def check(df: pd.DataFrame, contract: dict, resolve: Callable[[str], pd.DataFrame] | None = None) -> Report:
    """Evalúa la tabla. `resolve(tabla)` devuelve la tabla referida por una llave foránea."""
    table = contract["schema"][0]
    df = df.reset_index(drop=True)
    report = Report(pd.Series("", index=df.index, dtype="object"))
    properties = {p["name"]: p for p in table["properties"]}

    if missing := sorted(properties.keys() - set(df.columns)):
        report.table_errors.append(f"faltan columnas: {missing}")
    if extra := sorted(set(df.columns) - properties.keys()):
        report.table_errors.append(f"columnas sin contrato: {extra}")

    def flag(mask: pd.Series, reason: str):
        mask = mask.fillna(False).astype(bool)
        report.row_errors[mask] = report.row_errors[mask].where(report.row_errors[mask] == "", report.row_errors[mask] + "; ") + reason

    for name, prop in properties.items():
        if name not in df.columns:
            continue
        col, logical = df[name], prop["logicalType"]
        if logical not in TYPE_CHECKS:
            raise ContractError(f"{name}: logicalType '{logical}' no está soportado")
        if not TYPE_CHECKS[logical](col):
            report.table_errors.append(f"{name}: se esperaba {logical} y llegó {col.dtype}")
            continue
        if prop.get("required") or prop.get("primaryKey"):
            flag(col.isna(), f"{name} nulo")
        if logical == "array":
            _check_array(name, col, prop, flag)
            continue
        if prop.get("unique"):
            flag(col.notna() & col.duplicated(keep=False), f"{name} duplicado")
        if "enum" in prop:
            flag(col.notna() & ~col.isin([e["value"] for e in prop["enum"]]), f"{name} fuera de dominio")
        for option, value in (prop.get("logicalTypeOptions") or {}).items():
            present = col.notna()
            if logical in {"date", "timestamp"} and option != "format":
                value = pd.Timestamp(value)
            if option == "minimum":
                flag(present & (col < value), f"{name} < {value}")
            elif option == "maximum":
                flag(present & (col > value), f"{name} > {value}")
            elif option == "pattern":
                flag(present & ~col.astype("string").str.fullmatch(value).fillna(True), f"{name} no cumple el patrón")
            elif option in {"minLength", "maxLength"}:
                size = col.astype("string").str.len()
                flag(present & ((size < value) if option == "minLength" else (size > value)), f"{name} longitud inválida")
            elif option != "format":
                raise ContractError(f"{name}: opción '{option}' no está soportada")
        for relation in prop.get("relationships", []):
            other, other_column = relation["to"].split(".")
            if resolve is None:
                raise ContractError(f"{name}: no se puede comprobar la llave foránea hacia {other}")
            flag(col.notna() & ~col.isin(resolve(other)[other_column]), f"{name} sin registro en {other}")

    keys = [n for n, p in sorted(properties.items(), key=lambda kv: kv[1].get("primaryKeyPosition", 0)) if p.get("primaryKey")]
    if keys and set(keys) <= set(df.columns):
        flag(df.duplicated(subset=keys, keep=False), f"llave {'+'.join(keys)} duplicada")

    for rule in table.get("quality", []):
        _library_rule(df, rule, report)
    return report


def _library_rule(df: pd.DataFrame, rule: dict, report: Report):
    kind = rule.get("type", "library")
    if kind == "text":
        return
    if kind != "library":
        raise ContractError(f"regla de calidad de tipo '{kind}' no soportada")
    metric, args = rule["metric"], rule.get("arguments", {})
    columns = args.get("properties", [])
    if metric == "rowCount":
        value = len(df)
    elif metric == "duplicateValues":
        value = int(df.duplicated(subset=columns).sum())
    elif metric == "nullValues":
        value = int(df[columns].isna().any(axis=1).sum())
    elif metric == "missingValues":
        value = int(df[columns].isin(args["missingValues"]).any(axis=1).sum())
    elif metric == "invalidValues":
        value = int((~df[columns].isin(args["validValues"])).any(axis=1).sum())
    else:
        raise ContractError(f"métrica '{metric}' no soportada")
    if rule.get("unit") == "percent":
        value = 100 * value / len(df) if len(df) else 0.0
    for operator, test in OPERATORS.items():
        if operator in rule and not test(value, rule[operator]):
            message = f"{rule.get('name', metric)}: {value} no cumple {operator} {rule[operator]}"
            (report.warnings if rule.get("severity") == "warning" else report.table_errors).append(message)
