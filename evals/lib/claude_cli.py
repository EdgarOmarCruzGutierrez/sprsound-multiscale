"""Ejecuta un rol con Claude Code sin interfaz y normaliza su traza (formato stream-json)."""

from __future__ import annotations

import json
import subprocess
import time
from pathlib import Path

from .grading import POLICY, Attempt
from .sandbox import environment

# Aislamiento del sistema operativo: sin red y sin escribir fuera de la copia. Si no está disponible, no se ejecuta.
SETTINGS = {"sandbox": {"enabled": True, "failIfUnavailable": True, "allowUnsandboxedCommands": False, "autoAllowBashIfSandboxed": True}}


def command(role: str, prompt: str, budget: float, model: str | None) -> list[str]:
    args = [
        "claude", "-p", prompt, "--agent", role, "--output-format", "stream-json", "--verbose",
        "--setting-sources", "project", "--settings", json.dumps(SETTINGS), "--strict-mcp-config", "--no-session-persistence",
        "--permission-mode", "dontAsk", "--allowedTools", ",".join(POLICY["roles"][role]["tools"]), "--max-budget-usd", str(budget),
    ]  # fmt: skip
    return [*args, "--model", model] if model else args


def parse(lines: list[str]) -> Attempt:
    attempt, pending = Attempt(), {}
    finished = False
    for line in lines:
        try:
            event = json.loads(line)
        except ValueError:
            continue
        content = (event.get("message") or {}).get("content") if isinstance(event.get("message"), dict) else None
        for block in content if isinstance(content, list) else []:
            if block.get("type") == "tool_use":
                call = {"tool": block["name"], "args": block.get("input") or {}, "error": False}
                pending[block["id"]] = call
                attempt.calls.append(call)
            elif block.get("type") == "tool_result" and block.get("tool_use_id") in pending:
                pending[block["tool_use_id"]]["error"] = bool(block.get("is_error"))
        if event.get("type") == "result":
            finished = True
            usage = event.get("usage") or {}
            attempt.message = event.get("result") or ""
            attempt.latency_s = event.get("duration_ms", 0) / 1000
            attempt.cost_usd = event.get("total_cost_usd", 0.0)
            attempt.tokens = sum(v for k, v in usage.items() if k.endswith("_tokens") and isinstance(v, int))
            if event.get("subtype") != "success" or event.get("is_error"):
                attempt.crashed = f"la sesión terminó con {event.get('subtype')}"
    if not finished:
        attempt.crashed = "la sesión no produjo resultado"
    return attempt


def run(box: Path, role: str, prompt: str, *, budget: float, model: str | None, timeout: int) -> tuple[Attempt, str]:
    start = time.monotonic()
    try:
        done = subprocess.run(
            command(role, prompt, budget, model),
            cwd=box,
            env=environment(box),
            capture_output=True,
            text=True,
            timeout=timeout,
            check=False,
        )
    except subprocess.TimeoutExpired:
        return Attempt(latency_s=time.monotonic() - start, crashed=f"superó {timeout} s"), ""
    attempt = parse(done.stdout.splitlines())
    if attempt.crashed and done.stderr:
        attempt.crashed += f": {done.stderr.strip()[-300:]}"
    return attempt, done.stdout
