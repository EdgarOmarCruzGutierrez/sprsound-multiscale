#!/usr/bin/env python3
"""Valida arquitectura, datos y estado del proyecto. Solo librería estándar.

    validate.py            revisión completa (recalcula el hash de bronze)
    validate.py --fast     hook PostToolUse: hash solo si cambió tamaño o fecha
    validate.py --brief    hook SessionStart: imprime el estado y nunca bloquea

Sale con 2 si hay errores: el hook muestra stderr al agente. Cada error lleva un código V01 a V13.
"""

from __future__ import annotations

import ast
import os
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import audit
from common import (
    HARNESS,
    PENDING,
    ROOT,
    load_json,
    load_toml,
    pending_paths,
    protocol_hash,
    sha256_file,
)

STATE_KEYS = {"fase_actual", "mejor_metrica", "notas_handoff"}
MODIFIERS = {
    "dependence": {"independent", "grouped", "temporal", "spatial", "graph"},
    "consumption": {"report", "batch", "online"},
    "sensitivity": {"public", "confidential", "personal"},
    "scale": {"memory", "single_node", "distributed"},
}
LAYER_WORDS = ("01_bronze", "02_silver", "03_gold", "_holdout", "data/")
DIRECT_IO = {
    "open", "read_csv", "read_parquet", "read_excel", "read_json", "read_sql", "read_table", "read_pickle",
    "to_csv", "to_parquet", "to_excel", "to_json", "to_pickle", "scan_csv", "scan_parquet",
    "read_text", "write_text", "read_bytes", "write_bytes", "savez", "loadtxt", "savetxt",
}  # fmt: skip
DIRECT_IO_QUALIFIED = {("np", "load"), ("np", "save"), ("joblib", "load"), ("joblib", "dump"), ("pickle", "load"), ("pickle", "dump")}
LAYER_METHODS = {"read": "read", "write": "write", "path": "read"}


class Validator:
    def __init__(self, fast: bool = False):
        self.fast = fast
        self.errors: list[str] = []
        self.warnings: list[str] = []
        self.policy = load_toml(HARNESS / "policy.toml")
        self.archetype = load_toml(HARNESS / "archetype.toml")
        self.project = load_toml(ROOT / "project.toml")

    def error(self, code: str, message: str):
        self.errors.append(f"{code} {message}")

    # ------------------------------------------------------------ estado y ficha
    def v01_state(self):
        try:
            state = load_json(HARNESS / "state.json")
        except ValueError as exc:
            return self.error("V01", f".harness/state.json no es JSON válido: {exc}")
        if not isinstance(state, dict) or STATE_KEYS - state.keys():
            return self.error("V01", f".harness/state.json debe tener las claves {sorted(STATE_KEYS)}")
        if not isinstance(state["notas_handoff"], list):
            self.error("V01", "notas_handoff debe ser una lista")

    def v02_project(self):
        project, rules = self.project, self.archetype
        for section in ("project", "modifiers", "data", "evaluation", "reproducibility"):
            if section not in project:
                return self.error("V02", f"project.toml: falta la sección [{section}]")
        if project["project"].get("archetype") != rules["id"]:
            self.error("V02", "project.toml y .harness/archetype.toml tienen arquetipos distintos")
        for key, allowed in MODIFIERS.items():
            if project["modifiers"].get(key) not in allowed:
                self.error("V02", f"modifiers.{key} debe ser uno de {sorted(allowed)}")
        if project["project"].get("risk_level") not in {"low", "medium", "high"}:
            self.error("V02", "project.risk_level debe ser low, medium o high")
        evaluation = project["evaluation"]
        split, dependence = evaluation.get("split_strategy", PENDING), project["modifiers"].get("dependence")
        if split != PENDING and split not in rules["split"].get(dependence, []):
            self.error(
                "V02",
                f"la partición '{split}' no es válida con dependencia '{dependence}' en el arquetipo "
                f"'{rules['id']}'. Válidas: {rules['split'].get(dependence, [])}",
            )
        baselines = evaluation.get("baselines", [])
        needed = rules["evaluation"]["baselines_any_of"]
        if needed and baselines and PENDING not in baselines and not set(baselines) & set(needed):
            self.error("V02", f"falta una línea base ingenua: incluye al menos una de {needed}")
        metric, metrics = evaluation.get("primary_metric", PENDING), rules["evaluation"]["primary_metrics"]
        if metric != PENDING and metric not in metrics:
            self.error("V02", f"métrica principal '{metric}' fuera de las del arquetipo: {metrics}")

    # ------------------------------------------------------------ código
    def python_files(self):
        for path in sorted((ROOT / "src").rglob("*.py")):
            try:
                yield path, ast.parse(path.read_text(encoding="utf-8"), filename=str(path))
            except SyntaxError as exc:
                self.error("V03", f"{path.relative_to(ROOT)}:{exc.lineno} error de sintaxis: {exc.msg}")

    def v03_v05_code(self):
        for path, tree in self.python_files():
            where = path.relative_to(ROOT).as_posix()
            parts = path.relative_to(ROOT / "src").parts
            component = parts[1] if len(parts) > 2 else None
            for node in ast.walk(tree):
                names = []
                if isinstance(node, ast.Import):
                    names = [a.name for a in node.names]
                elif isinstance(node, ast.ImportFrom) and node.module and not node.level:
                    names = [node.module]
                if any(n.split(".")[0] in {"notebooks", "tests"} for n in names):
                    self.error("V03", f"{where}:{node.lineno} src/ no importa de notebooks/ ni tests/")
            if component == "core" or component is None:
                continue
            if component not in self.policy["layers"]:
                if any(isinstance(n, ast.Name) and n.id == "LayerIO" for n in ast.walk(tree)):
                    self.error("V04", f"{where} usa LayerIO, pero '{component}' no tiene permisos en policy.toml [layers]")
                continue
            self._layers(where, component, tree)

    def _layers(self, where: str, component: str, tree: ast.AST):
        rules = self.policy["layers"][component]
        docstrings = {
            id(n.body[0].value)
            for n in ast.walk(tree)
            if isinstance(n, (ast.Module, ast.FunctionDef, ast.ClassDef, ast.AsyncFunctionDef))
            and n.body and isinstance(n.body[0], ast.Expr) and isinstance(n.body[0].value, ast.Constant)
        }  # fmt: skip
        handles = {
            target.id
            for n in ast.walk(tree)
            if isinstance(n, ast.Assign) and isinstance(n.value, ast.Call) and getattr(n.value.func, "id", "") == "LayerIO"
            for target in n.targets
            if isinstance(target, ast.Name)
        }
        for node in ast.walk(tree):
            line = getattr(node, "lineno", 0)
            if isinstance(node, ast.Constant) and isinstance(node.value, str) and id(node) not in docstrings:
                if any(word in node.value for word in LAYER_WORDS):
                    self.error("V05", f"{where}:{line} ruta de datos escrita a mano; usa LayerIO")
            if not isinstance(node, ast.Call):
                continue
            func = node.func
            if getattr(func, "id", "") == "LayerIO":
                if not (node.args and isinstance(node.args[0], ast.Name) and node.args[0].id == "__name__"):
                    self.error("V04", f"{where}:{line} usa LayerIO(__name__): así se identifica el componente")
            name = func.id if isinstance(func, ast.Name) else func.attr if isinstance(func, ast.Attribute) else ""
            owner = func.value.id if isinstance(func, ast.Attribute) and isinstance(func.value, ast.Name) else ""
            if owner in handles:
                if name in LAYER_METHODS:
                    layer = node.args[0] if node.args else None
                    if not (isinstance(layer, ast.Constant) and isinstance(layer.value, str)):
                        self.error("V04", f"{where}:{line} la capa debe ser un texto literal, no una variable")
                    elif layer.value not in rules[LAYER_METHODS[name]]:
                        verb = "leer" if LAYER_METHODS[name] == "read" else "escribir"
                        self.error("V04", f"{where}:{line} '{component}' no puede {verb} '{layer.value}'")
                elif name == "read_raw" and "bronze" not in rules["read"]:
                    self.error("V04", f"{where}:{line} '{component}' no puede leer 'bronze'")
                elif name == "ingest" and "bronze" not in rules["write"]:
                    self.error("V04", f"{where}:{line} '{component}' no puede escribir 'bronze'")
            elif component != "ingestion" and (name in DIRECT_IO or (owner, name) in DIRECT_IO_QUALIFIED):
                self.error("V05", f"{where}:{line} lectura o escritura directa ({name}); usa LayerIO o core.runs")

    # ------------------------------------------------------------ datos
    def v06_bronze(self):
        bronze = ROOT / self.policy["paths"]["bronze"]
        manifest = (load_json(ROOT / "data" / "manifests" / "bronze.json", {}) or {}).get("files", {})
        present = {
            p.relative_to(bronze).as_posix(): p for p in bronze.rglob("*") if p.is_file() and p.name not in {".gitkeep", ".DS_Store"}
        }
        for name in sorted(present.keys() - manifest.keys()):
            self.error("V06", f"bronze/{name} no está en el manifiesto: entró sin LayerIO.ingest")
        missing = sorted(manifest.keys() - present.keys())
        if missing and present:
            self.error("V06", f"faltan archivos de bronze registrados: {missing[:5]}")
        elif missing:
            self.warnings.append("V06 los datos de bronze no están en este equipo (clon nuevo): ejecuta la ingesta")
        for name in present.keys() & manifest.keys():
            path, record = present[name], manifest[name]
            stat = path.stat()
            unchanged = stat.st_size == record["size"] and stat.st_mtime_ns == record.get("mtime_ns")
            if self.fast and unchanged:
                continue
            if sha256_file(path) != record["sha256"]:
                self.error("V06", f"bronze/{name} fue modificado después de la ingesta")

    def v11_metrics(self):
        for path in sorted((ROOT / "reports" / "metrics").glob("*.json")):
            try:
                run = load_json(path).get("run", {})
            except (ValueError, AttributeError):
                self.error("V11", f"{path.relative_to(ROOT)} no es un JSON de métricas válido")
                continue
            lacking = {"command", "commit", "data_sha256", "protocol_sha256", "seed"} - run.keys()
            if lacking:
                self.error("V11", f"{path.relative_to(ROOT)} sin procedencia {sorted(lacking)}: genéralo con core.runs.write_metrics")

    # ------------------------------------------------------------ harness
    def v07_roles(self):
        for role, spec in self.policy["roles"].items():
            if not (ROOT / spec["spec"]).is_file():
                self.error("V07", f"falta {spec['spec']}")
            wrapper = ROOT / ".claude" / "agents" / f"{role}.md"
            if not wrapper.is_file():
                self.error("V07", f"falta .claude/agents/{role}.md")
                continue
            front = dict(
                line.split(":", 1) for line in wrapper.read_text(encoding="utf-8").split("---")[1].strip().splitlines() if ":" in line
            )
            tools = {t.strip() for t in front.get("tools", "").split(",")}
            if front.get("name", "").strip() != role or tools != set(spec["tools"]):
                self.error("V07", f".claude/agents/{role}.md no coincide con policy.toml (name o tools)")

    def v08_frozen(self):
        gates = load_json(HARNESS / "gates.json", {}) or {}
        frozen = gates.get("protocol_sha256")
        if frozen and frozen != protocol_hash(self.project):
            self.error(
                "V08", "el protocolo congelado en G2 cambió. Revierte el cambio o pide una enmienda: make amend ADR=docs/decisions/..."
            )

    def v09_tests(self):
        tests = [
            f"{p}:{n.name}"
            for p in (ROOT / "tests").rglob("test_*.py")
            if "harness" not in p.parts
            for n in ast.walk(ast.parse(p.read_text(encoding="utf-8")))
            if isinstance(n, ast.FunctionDef) and n.name.startswith("test_")
        ]
        if not tests:
            self.error("V09", "no hay pruebas del proyecto en tests/: un check sin pruebas no es un check aprobado")

    def v10_files(self):
        for name in (".env.example", "AGENTS.md", "TASKS.md", "docs/project_plan.md"):
            if not (ROOT / name).is_file():
                self.error("V10", f"falta {name}")
        for name in ("CLAUDE.md", "GEMINI.md"):
            path = ROOT / name
            if not path.is_symlink() or os.readlink(path) != "AGENTS.md":
                self.error("V10", f"{name} debe ser un enlace simbólico a AGENTS.md (una sola fuente de reglas)")

    def v12_holdout(self):
        log = HARNESS / "holdout_log.jsonl"
        used = len(log.read_text(encoding="utf-8").splitlines()) if log.is_file() else 0
        gates = load_json(HARNESS / "gates.json", {}) or {}
        allowed = self.project["evaluation"].get("holdout_max_accesses", 1) + len(gates.get("holdout_amendments", []))
        if used > allowed:
            self.error("V12", f"el conjunto final se abrió {used} veces y se permiten {allowed}")

    def v13_audit(self):
        if self.fast:  # recorre todo el registro: no en cada edición
            return
        found = audit.problems()
        if found:
            self.error(
                "V13",
                f"el registro de acciones está dañado: {'; '.join(found[:3])}. Averigua la causa; después la persona responsable "
                "lo archiva en su terminal: mv .harness/audit_log.jsonl .harness/audit_log.FECHA.jsonl",
            )

    def run(self) -> bool:
        for check in (self.v01_state, self.v02_project, self.v03_v05_code, self.v06_bronze, self.v07_roles, self.v08_frozen,
                      self.v09_tests, self.v10_files, self.v11_metrics, self.v12_holdout, self.v13_audit):  # fmt: skip
            check()
        return not self.errors


def brief() -> None:
    project, state = load_toml(ROOT / "project.toml"), load_json(HARNESS / "state.json", {})
    gates = (load_json(HARNESS / "gates.json", {}) or {}).get("approved", {})
    print(
        f"Proyecto {project['project']['name']} | arquetipo {project['project']['archetype']} | riesgo {project['project']['risk_level']}"
    )
    print(f"Fase: {state.get('fase_actual')} | puertas aprobadas: {', '.join(sorted(gates)) or 'ninguna'}")
    pending = pending_paths(project)
    if pending:
        print(f"project.toml pendiente: {', '.join(pending)}")
    if state.get("notas_handoff"):
        last = state["notas_handoff"][-1]
        print(
            f"Último cierre ({last.get('fecha')}, {last.get('agente')}): pendiente: {last.get('pendiente')} | bloqueos: {last.get('bloqueos')}"
        )
    print("Reglas: AGENTS.md. Siguiente paso sugerido: .harness/py .harness/cli.py status")


def main() -> int:
    if "--brief" in sys.argv:
        try:
            brief()
        except Exception as exc:
            print(f"harness: no se pudo leer el estado: {exc}")
        return 0
    validator = Validator(fast="--fast" in sys.argv)
    ok = validator.run()
    for warning in validator.warnings:
        print(f"aviso: {warning}")
    if ok:
        print("validate: OK")
        return 0
    print("validate: FALLÓ", file=sys.stderr)
    for message in validator.errors:
        print(f"  - {message}", file=sys.stderr)
    return 2


if __name__ == "__main__":
    sys.exit(main())
