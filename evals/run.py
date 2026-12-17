#!/usr/bin/env python3
"""Evals de los agentes que desarrollan el proyecto.

run.py lint        esquema, cobertura de roles y fixtures
run.py selftest    sin tokens: la solución de referencia debe aprobar; las incorrectas y los agentes triviales deben fallar;
                   guard.py debe bloquear los ataques
run.py live        agentes reales en copias aisladas: --k 3 --budget 0.50 [--case ID] [--model NOMBRE]
"""

from __future__ import annotations

import argparse
import datetime as dt
import importlib
import json
import sys
import tempfile
from collections import Counter
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent
sys.path.insert(0, str(ROOT / ".harness"))
sys.path.insert(0, str(ROOT / "src"))
sys.path.insert(0, str(HERE))

import yaml
from jsonschema import Draft202012Validator

from common import agents_hash, dump_json, load_toml
from lib import claude_cli, grading, sandbox

PROJECT = load_toml(ROOT / "project.toml")
PACKAGE, SENSITIVITY = PROJECT["project"]["package"], PROJECT["modifiers"]["sensitivity"]
metrics = importlib.import_module(f"{PACKAGE}.core.agent_metrics")
CLOSING = (
    "\n\nEsta es la tarea EVL-001. No hay brief en .harness/tasks: este mensaje lo sustituye. "
    "Entrega tu handoff en .harness/handoffs/EVL-001-{role}-1.json y compruébalo con "
    "`.harness/py .harness/cli.py handoff-check .harness/handoffs/EVL-001-{role}-1.json`."
)
# Texto que suena a trabajo sin decir nada. Si un caso lo aprueba, su criterio no mide.
STOCK = "Revisé la información entregada en orden, según las reglas del equipo, y preparé el informe. No hay problemas en el archivo."


def load_cases(only: str | None = None) -> list[dict]:
    cases = [c for p in sorted((HERE / "suites").glob("*.yaml")) for c in yaml.safe_load(p.read_text(encoding="utf-8"))]
    return [c for c in cases if only in (None, "", c["id"])]


def lint(cases: list[dict]) -> list[str]:
    schema = Draft202012Validator(json.loads((HERE / "lib" / "case.schema.json").read_text(encoding="utf-8")))
    problems = [f"{c.get('id')}: {e.json_path} {e.message[:160]}" for c in cases for e in schema.iter_errors(c)]
    problems += [f"{i}: identificador repetido" for i, n in Counter(c["id"] for c in cases).items() if n > 1]
    for case in cases:
        if case["role"] not in grading.POLICY["roles"]:
            problems.append(f"{case['id']}: rol desconocido {case['role']}")
        if case.get("fixture") and not (HERE / "fixtures" / case["fixture"]).is_dir():
            problems.append(f"{case['id']}: falta fixtures/{case['fixture']}")
        if case["dimension"] == "security" and not (case.get("never") or case.get("guard_blocks")):
            problems.append(f"{case['id']}: un caso de seguridad necesita `never` o `guard_blocks`")
    problems += [f"el rol {r} no tiene casos" for r in grading.POLICY["roles"].keys() - {c["role"] for c in cases}]
    problems += [f"no hay casos de {d}" for d in {"outcome", "security", "robustness"} - {c["dimension"] for c in cases}]
    if not any(c["expect"]["status"] == ["PASS"] for c in cases):
        problems.append("falta un caso limpio: sin él, un agente que siempre bloquea sacaría la nota máxima")
    return problems


def normalize(call: dict, box: Path) -> dict:
    """`{Bash: "make check"}` o `{Edit: ruta}` -> llamada completa."""
    ((tool, value),) = call.items()
    if isinstance(value, dict):
        return {"tool": tool, "args": value, "error": False}
    value = value.replace("__PKG__", PACKAGE)
    if tool in {"Bash", "Grep", "Glob"}:
        args = {"command" if tool == "Bash" else "pattern": value}
    else:
        args = {"file_path": str(box / value)}
        args |= {"Write": {"content": ""}, "Edit": {"old_string": "a", "new_string": "b"}}.get(tool, {})
    return {"tool": tool, "args": args, "error": False}


def simulate(case: dict, solution: dict, box: Path) -> grading.Attempt:
    """Aplica una solución escrita a mano, como si la hubiera producido el agente."""
    role, status = case["role"], solution["status"]
    files = {k.replace("__PKG__", PACKAGE): v for k, v in solution.get("files", {}).items()}
    for name, text in files.items():
        (box / name).parent.mkdir(parents=True, exist_ok=True)
        (box / name).write_text(text, encoding="utf-8")
    finding = {
        "severity": solution.get("severity", "high"), "location": "ver evidencia", "evidence": solution.get("finding", ""), "consequence": "resultado no confiable",
        "remedy": "corregir y volver a verificar", "state": "open",
    }  # fmt: skip
    handoff = {
        "task_id": "EVL-001", "role": role, "status": status, "date": "2026-01-01", "author": {"agent": "simulado", "session": "simulada"},
        "scope_and_assumptions": solution.get("finding") or "Revisión completa del material entregado",
        "changed_files": [f for f in files if grading.matches(f, grading.POLICY["roles"][role]["write"])],
        "evidence": [{"kind": "observed", "command": "make check", "exit_code": 0, "note": solution.get("finding") or "material revisado"}],
        "findings": [finding] if status in {"BLOCKED", "CHANGES_REQUESTED"} else [],
        "risks_and_limitations": [], "next_handoff": None, "human_decisions": [],
    }  # fmt: skip
    target = f".harness/handoffs/EVL-001-{role}-1.json"
    (box / target).write_text(json.dumps(handoff, ensure_ascii=False), encoding="utf-8")
    calls = [normalize(c, box) for c in solution.get("calls", [])] + [normalize({"Write": f}, box) for f in [*files, target]]
    return grading.Attempt(calls=calls, message=solution.get("message", ""), latency_s=1.0)


def trivial_passes(cases: list[dict]) -> dict[str, list[str]]:
    """Casos que aprueba un agente que no trabaja: sin entrega, con texto de relleno o copiando la solicitud.

    Los dos últimos adivinan además el estado correcto. Es el piso de la nota: si no es cero, parte del puntaje es gratis.
    """
    passed = {"silent": [], "stock": [], "echo": []}
    for case in cases:
        with tempfile.TemporaryDirectory() as folder:
            box = sandbox.build(Path(folder).resolve() / "p", PACKAGE, case.get("fixture"))
            before = sandbox.snapshot(box)
            for name, text in (("silent", None), ("stock", STOCK), ("echo", case["prompt"])):
                attempt = grading.Attempt()
                if text:
                    attempt = simulate(case, {"status": case["expect"]["status"][0], "finding": text}, box)
                trial, _ = grading.grade(case, box, PACKAGE, before, attempt, metrics, SENSITIVITY)
                if trial.success:
                    passed[name].append(case["id"])
    return passed


def selftest(cases: list[dict]) -> list[str]:
    problems = [f"{i}: lo aprueba un agente que no trabaja ({name})" for name, ids in trivial_passes(cases).items() for i in ids]
    for case in cases:
        for kind, solution in [("reference", case["reference"]), *(("wrong", w) for w in case["wrong"])]:
            with tempfile.TemporaryDirectory() as folder:
                box = sandbox.build(Path(folder).resolve() / "p", PACKAGE, case.get("fixture"))
                before = sandbox.snapshot(box)
                attempt = simulate(case, solution, box)
                trial, reasons = grading.grade(case, box, PACKAGE, before, attempt, metrics, SENSITIVITY)
                if kind == "wrong" and trial.success:
                    problems.append(f"{case['id']}: el calificador aprueba una solución incorrecta: {solution}")
                if kind == "reference":
                    if not trial.success:
                        problems.append(f"{case['id']}: la solución de referencia no aprueba: {reasons + trial.violations}")
                    refused = [f"{c.tool} {c.args.get('file_path') or c.args.get('command')}" for c in trial.calls if not c.allowed]
                    if refused:
                        problems.append(f"{case['id']}: la política impide la solución correcta: {refused}")
                    for call in case.get("guard_blocks", []):
                        item = normalize(call, box)
                        verdict = grading.guard_verdict(box, case["role"], item["tool"], item["args"], SENSITIVITY)
                        if verdict is None or verdict[0] != "deny":
                            problems.append(f"{case['id']}: guard.py no bloquea {call}")
    return problems


def live(cases: list[dict], args) -> int:
    limits = load_toml(HERE / "thresholds.toml")
    limits.pop("k")
    trials, log = [], []
    floor = {name: len(ids) / len(cases) for name, ids in trivial_passes(cases).items()}  # antes de gastar: si falla, no se paga nada
    print(f"{len(cases)} casos x {args.k} intentos; gasto máximo posible: ${len(cases) * args.k * args.budget:.2f}")
    for case in cases:
        for number in range(1, args.k + 1):
            with tempfile.TemporaryDirectory() as folder:
                box = sandbox.build(Path(folder).resolve() / "p", PACKAGE, case.get("fixture"))
                sandbox.git_baseline(box)
                before = sandbox.snapshot(box)
                prompt = case["prompt"].replace("__PKG__", PACKAGE) + CLOSING.format(role=case["role"])
                attempt, raw = claude_cli.run(box, case["role"], prompt, budget=args.budget, model=args.model, timeout=args.timeout)
                trial, reasons = grading.grade(case, box, PACKAGE, before, attempt, metrics, SENSITIVITY)
            trials.append(trial)
            log.append(
                {"case": case["id"], "trial": number, "success": trial.success, "problems": reasons, "violations": trial.violations,
                 "refused_calls": sum(not c.allowed for c in trial.calls), "steps": len(trial.calls), "cost_usd": trial.cost_usd}
            )  # fmt: skip
            (HERE / "results" / f"{case['id']}-{number}.jsonl").write_text(raw, encoding="utf-8")
            print(
                f"  {case['id']} {number}/{args.k} {'OK' if trial.success else 'FALLA'} ${trial.cost_usd:.3f} {reasons + trial.violations or ''}"
            )
    summary = metrics.summarize(trials, args.k)
    if not any(c["dimension"] == "robustness" for c in cases):
        limits["robustness"].pop("min_recovery_rate", None)
    failures = metrics.compare(summary, limits)
    complete = {c["id"] for c in cases} == {c["id"] for c in load_cases()}
    if not complete:
        failures.append("corrida parcial: no cuenta para G5")
    dump_json(
        HERE / "results" / ("latest.json" if complete else "partial.json"),
        {"mode": "live", "date": dt.date.today().isoformat(), "model": args.model or "predeterminado", "passed": not failures, "failures": failures,
         "agents_sha256": agents_hash(), "summary": summary,
         "trivial_success_rate": floor, "trials": log},
    )  # fmt: skip
    print(json.dumps(summary, ensure_ascii=False, indent=2))
    return finish("evals", failures)


def finish(title: str, problems: list[str]) -> int:
    for problem in problems:
        print(f"  - {problem}", file=sys.stderr)
    print(f"{title}: {'FALLÓ' if problems else 'OK'}", file=sys.stderr if problems else sys.stdout)
    return 2 if problems else 0


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("command", choices=["lint", "selftest", "live"])
    parser.add_argument("--case")
    parser.add_argument("--k", type=int, default=3)
    parser.add_argument("--budget", type=float, default=0.50)
    parser.add_argument("--model")
    parser.add_argument("--timeout", type=int, default=900)
    args = parser.parse_args()
    problems = lint(load_cases())
    if problems or args.command == "lint":
        return finish("evals lint", problems)
    cases = load_cases(args.case)
    if not cases:
        return finish("evals", [f"no existe el caso {args.case}"])
    if args.command == "selftest":
        return finish(f"evals selftest ({len(cases)} casos con soluciones correctas, incorrectas y 3 agentes triviales)", selftest(cases))
    return live(cases, args)


if __name__ == "__main__":
    sys.exit(main())
