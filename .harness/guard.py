#!/usr/bin/env python3
"""Hook PreToolUse: decide ANTES de ejecutar si una herramienta respeta la política, y registra la decisión.

Entrada: JSON por stdin (tool_name, tool_input, cwd, agent_type).
Salida: 0 = sin objeción; 2 = bloqueado (el motivo va por stderr y lo lee el agente).
Para la sesión principal, los archivos de control devuelven `ask`: confirma la persona.
Cada llamada, permitida o no, queda en .harness/audit_log.jsonl (ver audit.py).
Ante cualquier error interno bloquea (falla cerrada), incluido no poder escribir el registro.
"""

from __future__ import annotations

import contextlib
import json
import os
import re
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import audit
from common import HARNESS, ROOT, load_toml, matches

WRITE_TOOLS = {"Write", "Edit", "MultiEdit", "NotebookEdit"}
READ_TOOLS = {"Read", "Grep", "Glob"}


def relative(path: str, cwd: str) -> str | None:
    """Ruta relativa a la raíz con enlaces resueltos; None si está fuera del proyecto."""
    absolute = Path(os.path.expanduser(path))
    if not absolute.is_absolute():
        absolute = Path(cwd) / absolute
    try:
        return absolute.resolve().relative_to(ROOT).as_posix()
    except ValueError:
        return None


def check_write(path: str, cwd: str, role: str | None, policy: dict, scratch: str | None):
    rel = relative(path, cwd)
    if rel is None:
        in_scratch = scratch and Path(path).resolve().is_relative_to(Path(scratch).resolve())
        if role and not in_scratch:
            return "deny", f"el rol {role} no escribe fuera del proyecto: {path}"
        return None
    protected = policy["protected"]
    if not matches(rel, protected["exceptions"]):
        if matches(rel, protected["deny_write"]):
            return "deny", f"{rel} está protegido; solo lo modifican core/ o .harness/cli.py"
        if matches(rel, protected["ask_write"]):
            if role:
                return "deny", f"el rol {role} no modifica los controles del harness ({rel})"
            return "ask", f"{rel} controla al harness: confirma el cambio y registra un ADR"
    if role and not matches(rel, policy["roles"][role]["write"]):
        allowed = ", ".join(policy["roles"][role]["write"])
        return "deny", f"el rol {role} no puede escribir {rel}. Permitido: {allowed}. Entrega el hallazgo en tu handoff"
    return None


def check_read(tool: str, tool_input: dict, cwd: str, policy: dict, sensitivity: str):
    raw = tool_input.get("file_path") or tool_input.get("path") or ""
    rel = relative(raw, cwd) if raw else ""
    if rel is None:
        return None
    protected = policy["protected"]
    if rel and not matches(rel, protected["exceptions"]) and matches(rel, protected["deny_read"]):
        return "deny", f"{rel} contiene credenciales o el conjunto final; no se lee"
    if sensitivity in policy["privacy"]["sensitivities"] and tool in {"Read", "Grep"}:
        roots = [p.removesuffix("/**") for p in policy["privacy"]["row_level"]]
        if rel and (matches(rel, policy["privacy"]["row_level"]) or rel in roots or rel == "data"):
            if not rel.endswith(".gitkeep"):
                return "deny", f"{rel} tiene registros personales: usa código que devuelva solo agregados"
        if tool == "Grep" and rel in ("", ".") and not (tool_input.get("glob") or tool_input.get("type")):
            return "deny", "con datos personales, acota Grep a una carpeta (src/, docs/, tests/...)"
    return None


def check_bash(command: str, role: str | None, policy: dict, sensitivity: str):
    flat = " ".join(command.split())
    for pattern, reason in policy["bash"]["deny"]:
        if re.search(pattern, flat):
            return "deny", f"comando bloqueado: {reason}"
    if sensitivity in policy["privacy"]["sensitivities"]:
        if re.search(r"\b(cat|head|tail|less|more|grep|rg|awk|sed|cut|strings|xxd)\b.*\bdata/(0[123]_|quarantine)", flat):
            return "deny", "comando bloqueado: muestra registros personales"
    if role and policy["roles"][role]["bash"] == "checks":
        if "\n" in command.strip() or not any(re.match(p, command.strip()) for p in policy["bash"]["checks"]):
            return "deny", f"el rol {role} solo ejecuta verificaciones (make check, git diff, pytest...), sin encadenar"
    return None


def decide(event: dict, policy: dict, sensitivity: str):
    tool, tool_input = event.get("tool_name", ""), event.get("tool_input") or {}
    cwd = event.get("cwd") or str(ROOT)
    agent = event.get("agent_type") or None
    role = agent if agent in policy["roles"] else None
    if role and tool in WRITE_TOOLS | READ_TOOLS | {"Bash"} and tool not in policy["roles"][role]["tools"]:
        return "deny", f"el rol {role} no tiene la herramienta {tool}"
    if tool in WRITE_TOOLS:
        path = tool_input.get("file_path") or tool_input.get("notebook_path")
        if not path:
            return "deny", f"{tool} sin ruta de archivo"
        return check_write(path, cwd, role, policy, event.get("scratchpad_dir"))
    if tool in READ_TOOLS:
        return check_read(tool, tool_input, cwd, policy, sensitivity)
    if tool == "Bash":
        return check_bash(tool_input.get("command", ""), role, policy, sensitivity)
    return None


def main() -> int:
    event = {}
    try:
        event = json.load(sys.stdin)
        policy = load_toml(HARNESS / "policy.toml")
        sensitivity = load_toml(ROOT / "project.toml")["modifiers"]["sensitivity"]
        verdict = decide(event, policy, sensitivity)
        audit.record(event, verdict, sensitivity)
    except Exception as exc:
        with contextlib.suppress(Exception):  # ya se va a bloquear: si el registro es lo que falla, no hay más que hacer
            audit.record(event, ("deny", f"error interno: {type(exc).__name__}"), "personal")
        print(f"guard: error interno, se bloquea por seguridad: {type(exc).__name__}: {exc}", file=sys.stderr)
        return 2
    if verdict is None:
        return 0
    action, reason = verdict
    if action == "ask":
        output = {"hookEventName": "PreToolUse", "permissionDecision": "ask", "permissionDecisionReason": reason}
        print(json.dumps({"hookSpecificOutput": output}, ensure_ascii=False))
        return 0
    print(f"guard: {reason}", file=sys.stderr)
    return 2


if __name__ == "__main__":
    sys.exit(main())
