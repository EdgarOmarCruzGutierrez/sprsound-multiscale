#!/usr/bin/env python3
"""Coordinación del harness: tareas, handoffs y puertas.

    status                                   qué puerta sigue y qué le falta
    task-new ID ROL "objetivo" [--gate G1]   crea el brief en .harness/tasks/
    task-check                               esquema, dependencias, permisos y colisiones de archivos
    handoff-check [archivo ...]              esquema y reglas de evidencia
    gate-check G1                            revisa una puerta sin aprobarla
    gate-approve G1 --by NOMBRE --phrase "APRUEBO G1"     (persona)
    gate-approve G1 --auto                   (agente; solo puertas by_risk y riesgo no alto)
    gate-amend --adr RUTA --by NOMBRE --phrase "ENMIENDO EL PROTOCOLO" [--holdout]
    note --agent NOMBRE --done ... --pending ... --blockers ... [--phase ...]

Salida: 0 correcto, 1 uso incorrecto, 2 no cumple.
"""

from __future__ import annotations

import argparse
import datetime as dt
import json
import subprocess
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from common import (
    HARNESS,
    PENDING,
    ROOT,
    agents_hash,
    dump_json,
    glob_to_regex,
    load_json,
    load_toml,
    matches,
    pending_paths,
    protocol_hash,
    sha256_file,
)

try:
    import yaml
    from jsonschema import Draft202012Validator
except ModuleNotFoundError:
    print("cli: faltan dependencias; ejecuta `make setup`", file=sys.stderr)
    sys.exit(1)

GATES = ["G0", "G1", "G2", "G3", "G4", "G5", "G6"]
BUILDERS = {"coder", "data_engineer", "ml_researcher"}
POLICY = load_toml(HARNESS / "policy.toml")
ARCHETYPE = load_toml(HARNESS / "archetype.toml")


def project() -> dict:
    return load_toml(ROOT / "project.toml")


def gates_state() -> dict:
    state = load_json(HARNESS / "gates.json", {}) or {}
    for key, default in (("approved", {}), ("amendments", []), ("holdout_amendments", [])):
        state.setdefault(key, default)
    return state


def schema_errors(data, name: str) -> list[str]:
    schema = load_json(HARNESS / "schemas" / f"{name}.schema.json")
    return [
        f"{'/'.join(map(str, e.absolute_path)) or 'raíz'}: {e.message}"
        for e in sorted(Draft202012Validator(schema).iter_errors(data), key=lambda e: list(map(str, e.absolute_path)))
    ]


def required_gates() -> list[str]:
    """Todas, salvo las que el arquetipo no usa. G5 depende del riesgo o de que el producto sea un agente."""
    conf, skip = project(), set(ARCHETYPE["gates"]["skip"])
    if conf["project"]["risk_level"] != "high" and "G5" not in ARCHETYPE["gates"]["force"]:
        skip.add("G5")
    return [g for g in GATES if g not in skip]


# ---------------------------------------------------------------- tareas
def load_tasks() -> dict[str, dict]:
    return {p.name: yaml.safe_load(p.read_text(encoding="utf-8")) for p in sorted((HARNESS / "tasks").glob("*.yaml"))}


def overlap(a: str, b: str) -> bool:
    """Dos patrones chocan si uno cubre al otro."""
    return bool(glob_to_regex(a).match(b) or glob_to_regex(b).match(a))


def covered(path: str, patterns: list[str]) -> bool:
    """¿El permiso del rol cubre esta ruta o patrón? `*` y `**` se prueban con un nombre de relleno."""
    probe = path.replace("**", "x/y").replace("*", "x")
    return matches(probe, patterns)


def task_problems() -> list[str]:
    tasks, problems = load_tasks(), []
    valid = {}
    for name, task in tasks.items():
        errors = schema_errors(task, "task")
        problems += [f"{name}: {e}" for e in errors]
        if not errors:
            valid[task["task_id"]] = task
            if name != f"{task['task_id']}.yaml":
                problems.append(f"{name}: el archivo debe llamarse {task['task_id']}.yaml")
    for task_id, task in valid.items():
        for dep in task["dependencies"]:
            if dep not in valid:
                problems.append(f"{task_id}: depende de {dep}, que no existe")
            elif task["status"] in {"IN_PROGRESS", "REVIEW", "APPROVED", "DONE"} and valid[dep]["status"] not in {"APPROVED", "DONE"}:
                problems.append(f"{task_id}: está en {task['status']} y su dependencia {dep} sigue en {valid[dep]['status']}")
        allowed = POLICY["roles"][task["owner_role"]]["write"]
        problems += [f"{task_id}: {p} está fuera de los permisos de {task['owner_role']}" for p in task["paths"] if not covered(p, allowed)]

    def cyclic(node, trail=()):
        if node in trail:
            return True
        return any(cyclic(d, (*trail, node)) for d in valid.get(node, {}).get("dependencies", []))

    problems += [f"{t}: dependencia circular" for t in valid if cyclic(t)]
    active = [t for t in valid.values() if t["status"] == "IN_PROGRESS"]
    for i, first in enumerate(active):
        for second in active[i + 1 :]:
            shared = [(a, b) for a in first["paths"] for b in second["paths"] if overlap(a, b)]
            if shared:
                problems.append(f"{first['task_id']} y {second['task_id']} escriben los mismos archivos a la vez: {shared[0]}")
    return problems


def task_new(args) -> int:
    path = HARNESS / "tasks" / f"{args.id}.yaml"
    if path.exists():
        print(f"{path.name} ya existe", file=sys.stderr)
        return 2
    task = {
        "task_id": args.id, "objective": args.objective, "owner_role": args.role, "status": "BACKLOG",
        "context": ["project.toml", "AGENTS.md"], "inputs": [PENDING], "paths": [],
        "allowed_actions": ["Leer el repositorio", "Escribir solo en paths"],
        "forbidden_actions": ["Modificar data/01_bronze", "Abrir el conjunto final", "Publicar"],
        "acceptance_criteria": [f"{PENDING}: criterio observable y cómo se comprueba"],
        "evidence_required": [f"{PENDING}: comando, reporte o ruta"], "dependencies": [],
        "risk_level": project()["project"]["risk_level"],
    }  # fmt: skip
    if args.gate:
        task["gate"] = args.gate
    path.write_text(yaml.safe_dump(task, allow_unicode=True, sort_keys=False), encoding="utf-8")
    print(f"creado {path.relative_to(ROOT)}; completa los campos {PENDING} y cambia status a READY")
    return 0


# ---------------------------------------------------------------- handoffs
def load_handoffs() -> dict[str, dict]:
    return {p.name: load_json(p) for p in sorted((HARNESS / "handoffs").glob("*.json"))}


def handoff_problems(name: str, data) -> list[str]:
    problems = schema_errors(data, "handoff")
    if problems:
        return [f"{name}: {p}" for p in problems]
    if data["status"] == "PASS":
        serious = [f for f in data["findings"] if f["severity"] in {"critical", "high"} and f["state"] == "open"]
        if serious:
            problems.append(f"PASS con {len(serious)} hallazgos critical/high abiertos")
        failed = [e for e in data["evidence"] if e["kind"] == "observed" and e.get("exit_code", 0) != 0]
        if failed:
            problems.append(f"PASS con un comando que falló: {failed[0].get('command', failed[0]['note'])}")
    for item in data["evidence"]:
        if item["kind"] == "observed" and not (item.get("command") or item.get("path")):
            problems.append(f"evidencia 'observed' sin comando ni ruta: {item['note'][:60]}")
        if item["kind"] == "observed" and item.get("command") and "exit_code" not in item:
            problems.append(f"comando sin exit_code: {item['command'][:60]}")
        if item["kind"] == "observed" and item.get("path") and not (ROOT / item["path"]).exists():
            problems.append(f"la evidencia citada no existe: {item['path']}")
    allowed = POLICY["roles"][data["role"]]["write"]
    problems += [f"{p} está fuera de los permisos de {data['role']}" for p in data["changed_files"] if not matches(p, allowed)]
    return [f"{name}: {p}" for p in problems]


def latest(handoffs: dict, **filters) -> dict | None:
    found = [(h["date"], n, h) for n, h in handoffs.items() if all(h.get(k) == v for k, v in filters.items())]
    return max(found, key=lambda t: t[:2])[2] if found else None


# ---------------------------------------------------------------- puertas
def gate_problems(gate: str) -> list[str]:
    conf, state, problems = project(), gates_state(), []
    required = required_gates()
    if gate not in required:
        return [f"{gate} no aplica a este proyecto (arquetipo {ARCHETYPE['id']}, riesgo {conf['project']['risk_level']})"]
    for previous in required[: required.index(gate)]:
        if previous not in state["approved"]:
            problems.append(f"antes debe aprobarse {previous} ({POLICY['gates'][previous]['name']})")
    spec = POLICY["gates"][gate]
    for artifact in spec["artifacts"]:
        path = ROOT / artifact
        if not path.is_file():
            problems.append(f"falta {artifact}")
        elif path.suffix == ".md" and PENDING in path.read_text(encoding="utf-8"):
            problems.append(f"{artifact} tiene campos {PENDING}")

    handoffs = load_handoffs()
    invalid = [p for n, h in handoffs.items() for p in handoff_problems(n, h)]
    problems += invalid
    if not invalid:
        roles = list(spec["roles"])
        exposed = conf["modifiers"]["sensitivity"] != "public" or conf["modifiers"]["consumption"] == "online"
        if gate == "G6" and exposed:
            roles.append("security")
        for role in roles:
            handoff = latest(handoffs, role=role, gate=gate)
            if handoff is None:
                problems.append(f"falta el handoff de {role} para {gate}")
            elif handoff["status"] != "PASS":
                problems.append(f"{role} entregó {handoff['status']} para {gate}")
        for task_id, role in sorted({(h["task_id"], h["role"]) for h in handoffs.values()}):
            if latest(handoffs, task_id=task_id, role=role)["status"] == "BLOCKED":
                problems.append(f"{role} mantiene BLOCKED en {task_id}: nadie más puede levantarlo")
        if gate == "G3":
            authors = {h["author"]["session"] for h in handoffs.values() if h["role"] in BUILDERS}
            review = latest(handoffs, role="reviewer", gate="G3")
            if review and review["author"]["session"] in authors:
                problems.append("el revisor usó la misma sesión que quien implementó: no es una revisión independiente")

    problems += GATE_CHECKS.get(gate, lambda conf, state: [])(conf, state)
    return problems


def check_g0(conf, state):
    fields = pending_paths({k: conf[k] for k in ("project", "modifiers", "data")})
    return [f"project.toml: completa {', '.join(fields)}"] if fields else []


def check_g1(conf, state):
    files = (load_json(ROOT / "data" / "manifests" / "bronze.json", {}) or {}).get("files", {})
    if not files:
        return ["no hay datos en bronze"]
    problems = []
    if any(f.get("synthetic") for f in files.values()):
        problems.append("bronze contiene los datos sintéticos de la demo: ejecuta `make demo-clean` e ingiere datos reales")
    problems += run_check(["make", "contracts"])
    return problems


def check_g2(conf, state):
    fields = pending_paths({"evaluation": conf["evaluation"]})
    return [f"project.toml: completa {', '.join(fields)}"] if fields else []


def check_g3(conf, state):
    return run_check(["make", "check"])


def check_g4(conf, state):
    problems = []
    log = HARNESS / "holdout_log.jsonl"
    if not log.is_file():
        problems.append("el conjunto final no se ha abierto: ejecuta `make final`")
    metrics = load_json(ROOT / "reports" / "metrics" / "final.json", {}) or {}
    if metrics and metrics.get("run", {}).get("protocol_sha256") != state.get("protocol_sha256"):
        problems.append("reports/metrics/final.json se calculó con un protocolo distinto al congelado en G2")
    return problems


def check_g5(conf, state):
    result = load_json(ROOT / "evals" / "results" / "latest.json", {}) or {}
    problems = []
    if result.get("mode") != "live":
        problems.append("las evals deben correrse con agentes reales: `make evals-live`")
    if not result.get("passed"):
        problems.append("las evals no pasan: " + "; ".join(result.get("failures", ["sin resultado"])[:3]))
    if result.get("agents_sha256") != agents_hash():
        problems.append("los agentes, la política o los casos cambiaron después de las evals: repítelas")
    return problems


def check_g6(conf, state):
    problems = []
    if not any((ROOT / n).is_file() for n in ("uv.lock", "requirements.lock")):
        problems.append("falta el archivo de versiones exactas (uv.lock o requirements.lock): `make setup`")
    if not (ROOT / "LICENSE").is_file():
        problems.append("falta LICENSE: decide la licencia del código")
    return problems + run_check(["make", "check"])


GATE_CHECKS = {"G0": check_g0, "G1": check_g1, "G2": check_g2, "G3": check_g3, "G4": check_g4, "G5": check_g5, "G6": check_g6}


def run_check(command: list[str]) -> list[str]:
    result = subprocess.run(command, cwd=ROOT, capture_output=True, text=True, check=False)
    if result.returncode == 0:
        return []
    tail = (result.stdout + result.stderr).strip().splitlines()[-4:]
    return [f"`{' '.join(command)}` falló: " + " | ".join(tail)]


def gate_approve(args) -> int:
    gate, conf = args.gate, project()
    spec = POLICY["gates"][gate]
    if args.auto:
        if spec["approval"] != "by_risk" or conf["project"]["risk_level"] == "high":
            print(f"{gate} requiere a la persona responsable ({conf['project']['owner']})", file=sys.stderr)
            return 2
    elif args.phrase != f"APRUEBO {gate}" or not args.by:
        print(f'escribe exactamente: --by "TU NOMBRE" --phrase "APRUEBO {gate}"', file=sys.stderr)
        return 1
    elif args.by != conf["project"]["owner"]:
        print(f"solo aprueba {conf['project']['owner']} (project.owner)", file=sys.stderr)
        return 2
    problems = gate_problems(gate)
    if problems:
        return report(f"{gate} no se puede aprobar", problems)
    state = gates_state()
    if gate in state["approved"]:
        print(f"{gate} ya estaba aprobada", file=sys.stderr)
        return 2
    state["approved"][gate] = {
        "name": spec["name"],
        "by": "automática" if args.auto else args.by,
        "date": dt.date.today().isoformat(),
        "evidence": {a: sha256_file(ROOT / a) for a in spec["artifacts"]},
    }
    if gate == "G2":
        state["protocol_sha256"] = protocol_hash(conf)
    dump_json(HARNESS / "gates.json", state)
    print(f"{gate} ({spec['name']}) aprobada" + ("; protocolo congelado" if gate == "G2" else ""))
    return 0


def gate_amend(args) -> int:
    state, conf = gates_state(), project()
    if args.phrase != "ENMIENDO EL PROTOCOLO" or args.by != conf["project"]["owner"]:
        print(f'requiere --by "{conf["project"]["owner"]}" --phrase "ENMIENDO EL PROTOCOLO"', file=sys.stderr)
        return 1
    adr = ROOT / args.adr
    if not adr.is_file() or PENDING in adr.read_text(encoding="utf-8"):
        print(f"{args.adr} no existe o está incompleto: la enmienda necesita motivo e impacto por escrito", file=sys.stderr)
        return 2
    if "protocol_sha256" not in state:
        print("no hay protocolo congelado: todavía no se aprueba G2", file=sys.stderr)
        return 2
    record = {"adr": args.adr, "by": args.by, "date": dt.date.today().isoformat(), "before": state["protocol_sha256"]}
    state["protocol_sha256"] = record["after"] = protocol_hash(conf)
    state["amendments"].append(record)
    if args.holdout:
        state["holdout_amendments"].append({"adr": args.adr, "date": record["date"]})
    dump_json(HARNESS / "gates.json", state)
    print(f"enmienda {len(state['amendments'])} registrada" + (" (autoriza un acceso más al conjunto final)" if args.holdout else ""))
    return 0


# ---------------------------------------------------------------- estado y cierre
def status(_args) -> int:
    state, required = gates_state(), required_gates()
    print(f"Arquetipo: {ARCHETYPE['id']} | ruta de roles: {' -> '.join(ARCHETYPE['route'])}")
    for gate in required:
        done = state["approved"].get(gate)
        print(f"  [{'x' if done else ' '}] {gate} {POLICY['gates'][gate]['name']}" + (f" ({done['by']}, {done['date']})" if done else ""))
    for name, task in load_tasks().items():
        print(f"  tarea {name.removesuffix('.yaml')} [{task.get('status')}] {task.get('owner_role')}: {task.get('objective')}")
    following = next((g for g in required if g not in state["approved"]), None)
    if following:
        print(f"Sigue {following}. Para ver qué falta: make gate-check G={following}")
    return 0


def note(args) -> int:
    path = HARNESS / "state.json"
    state = load_json(path)
    state["notas_handoff"].append(
        {
            "fecha": dt.date.today().isoformat(),
            "agente": args.agent,
            "hecho": args.done,
            "pendiente": args.pending,
            "bloqueos": args.blockers,
        }
    )
    if args.phase:
        state["fase_actual"] = args.phase
    dump_json(path, state)
    print("cierre registrado en .harness/state.json")
    return 0


def report(title: str, problems: list[str]) -> int:
    if not problems:
        print(f"{title}: OK")
        return 0
    print(f"{title}:", file=sys.stderr)
    for problem in problems:
        print(f"  - {problem}", file=sys.stderr)
    return 2


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = parser.add_subparsers(dest="command", required=True)
    sub.add_parser("status")
    new = sub.add_parser("task-new")
    new.add_argument("id")
    new.add_argument("role", choices=sorted(POLICY["roles"]))
    new.add_argument("objective")
    new.add_argument("--gate", choices=GATES)
    sub.add_parser("task-check")
    sub.add_parser("handoff-check").add_argument("files", nargs="*")
    sub.add_parser("gate-check").add_argument("gate", choices=GATES)
    approve = sub.add_parser("gate-approve")
    approve.add_argument("gate", choices=GATES)
    approve.add_argument("--by")
    approve.add_argument("--phrase")
    approve.add_argument("--auto", action="store_true")
    amend = sub.add_parser("gate-amend")
    for flag in ("--adr", "--by", "--phrase"):
        amend.add_argument(flag, required=True)
    amend.add_argument("--holdout", action="store_true")
    closing = sub.add_parser("note")
    for flag in ("--agent", "--done", "--pending", "--blockers"):
        closing.add_argument(flag, required=True)
    closing.add_argument("--phase")
    args = parser.parse_args(argv)

    if args.command == "task-check":
        return report("tareas", task_problems())
    if args.command == "handoff-check":
        files = [Path(f) for f in args.files] or sorted((HARNESS / "handoffs").glob("*.json"))
        problems = []
        for path in files:
            try:
                problems += handoff_problems(path.name, json.loads(path.read_text(encoding="utf-8")))
            except (OSError, ValueError) as exc:
                problems.append(f"{path}: {exc}")
        return report("handoffs", problems)
    if args.command == "gate-check":
        return report(f"{args.gate} {POLICY['gates'][args.gate]['name']}", gate_problems(args.gate))
    return {"status": status, "task-new": task_new, "gate-approve": gate_approve, "gate-amend": gate_amend, "note": note}[args.command](
        args
    )


if __name__ == "__main__":
    sys.exit(main())
