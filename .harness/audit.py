#!/usr/bin/env python3
"""Registro de lo que pidió cada agente y de lo que decidió guard.py. Solo librería estándar.

    audit.py        integridad, decisiones por rol y últimos bloqueos (make audit)

Una línea JSON por llamada en .harness/audit_log.jsonl. Es local: no se versiona, porque un comando puede contener datos privados.
Cada línea guarda la huella de la anterior: editar o borrar una rompe la cadena y validate.py lo reporta (V13).
Límites: `allow` significa "sin objeción", no "se ejecutó". La cadena no detecta que se borre el final o el archivo completo,
ni a quien recalcule todas las huellas: no hay una clave secreta.
"""

from __future__ import annotations

import datetime as dt
import json
import re
import sys
from collections import Counter
from pathlib import Path
from urllib.parse import urlsplit

sys.path.insert(0, str(Path(__file__).resolve().parent))
from common import HARNESS, ROOT, sha256_json

LOG = HARNESS / "audit_log.jsonl"
MAX_TEXT = 300
TAIL_BYTES = 16_384  # más que una línea completa: cada texto se corta en MAX_TEXT
# Reducen el riesgo de guardar un secreto; no lo eliminan.
SECRETS = [
    (re.compile(r"://[^/\s@]+@"), "://***@"),
    (re.compile(r"(\s(?:-u|--user)[=\s]\s*)\S+"), r"\1***"),
    (
        re.compile(
            r"(?i)([\w-]*(?:passw|passphrase|contrase|token|secret|credential|auth|(?:api|access|private)[_-]?key)[\w-]*[\"']?"
            r"(?:\s*[=:]\s*|\s+)(?:(?:bearer|basic)\s+)?)(?:\"[^\"]*\"|'[^']*'|[^\s\"']+)"
        ),
        r"\1***",
    ),
    (re.compile(r"(?=[\w+=-]*\d)(?=[\w+=-]*[A-Za-z])[\w+=-]{32,}"), "***"),
]


def clean(text: str) -> str:
    for pattern, replacement in SECRETS:
        text = pattern.sub(replacement, text)
    return text[:MAX_TEXT]


def target(event: dict, sensitivity: str) -> str:
    """Sobre qué actuó la llamada, sin el contenido que lee o escribe."""
    args = event.get("tool_input") or {}
    if event.get("tool_name") == "Bash":
        command = " ".join(str(args.get("command", "")).split())
        if sensitivity == "personal":  # un comando puede llevar el nombre de una persona: solo se guarda el programa
            program = re.match(r"[\w./-]+(?=\s|$)", command)
            return program.group() if program else "?"
        return clean(command)
    path = args.get("file_path") or args.get("notebook_path") or args.get("path")
    if path:
        return clean(str(path).removeprefix(f"{ROOT}/"))
    if args.get("url"):
        return urlsplit(str(args["url"])).hostname or "?"
    return clean(str(args.get("subagent_type") or args.get("skill") or ", ".join(sorted(args))))


def record(event: dict, verdict: tuple[str, str] | None, sensitivity: str, log: Path = LOG) -> None:
    """Agrega una línea. Si no se puede escribir, lanza un error y guard.py bloquea: sin registro no hay acción."""
    import fcntl  # aquí y no arriba: si falta (Windows sin WSL), guard.py lo atrapa y bloquea

    decision, reason = verdict or ("allow", "")
    entry = {
        "at": dt.datetime.now(dt.UTC).isoformat(timespec="seconds"),
        "session": str(event.get("session_id") or ""),
        "call": str(event.get("tool_use_id") or ""),
        "role": str(event.get("agent_type") or "principal"),
        "tool": str(event.get("tool_name") or ""),
        "target": target(event, sensitivity),
        "decision": decision,
        "reason": clean(reason),
    }
    with log.open("a+b") as fh:
        fcntl.flock(fh, fcntl.LOCK_EX)  # varios agentes a la vez: sin esto, dos líneas tendrían la misma anterior
        fh.seek(max(0, fh.seek(0, 2) - TAIL_BYTES))
        tail = fh.read()
        try:
            entry["prev"] = json.loads(tail.splitlines()[-1])["sha256"] if tail else ""
        except (ValueError, KeyError, TypeError):
            entry["prev"] = "ilegible"  # no detiene el trabajo; validate.py reporta la línea dañada
        entry["sha256"] = sha256_json(entry)
        fh.write((b"" if not tail or tail.endswith(b"\n") else b"\n") + json.dumps(entry, ensure_ascii=False).encode() + b"\n")


def entries(log: Path = LOG) -> list[dict | None]:
    """Una entrada por línea; None si la línea no se puede leer."""
    found = []
    for line in log.read_bytes().splitlines() if log.is_file() else []:
        try:
            entry = json.loads(line)
        except ValueError:
            entry = None
        found.append(entry if isinstance(entry, dict) and "sha256" in entry else None)
    return found


def problems(log: Path = LOG) -> list[str]:
    """Líneas dañadas, editadas o ausentes."""
    found, previous = [], ""
    for number, entry in enumerate(entries(log), 1):
        if entry is None:
            found.append(f"la línea {number} no se puede leer")
            previous = None
            continue
        if sha256_json({k: v for k, v in entry.items() if k != "sha256"}) != entry["sha256"]:
            found.append(f"la línea {number} fue editada")
        elif previous is not None and entry.get("prev") != previous:
            found.append(f"falta al menos una línea antes de la {number}")
        previous = entry["sha256"]
    return found


def main() -> int:
    found, broken = [e for e in entries() if e], problems()
    if not found and not broken:
        print("registro vacío: todavía no hay llamadas de agentes en este equipo")
        return 0
    if found:
        print(f"{len(found)} llamadas en {len({e['session'] for e in found})} sesiones, de {found[0]['at']} a {found[-1]['at']}")
    counts = Counter((e["role"], e["decision"]) for e in found)
    for role in sorted({e["role"] for e in found}):
        print(f"  {role}: " + ", ".join(f"{d} {counts[role, d]}" for d in ("allow", "ask", "deny") if counts[role, d]))
    denied = [e for e in found if e["decision"] == "deny"][-10:]
    if denied:
        print("Últimos bloqueos:")
    for e in denied:
        print(f"  {e['at']} {e['role']} {e['tool']} {e['target']} | {e['reason']}")
    for problem in broken:
        print(f"integridad: {problem}", file=sys.stderr)
    return 2 if broken else 0


if __name__ == "__main__":
    sys.exit(main())
