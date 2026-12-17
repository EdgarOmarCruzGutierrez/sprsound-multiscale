"""El lector de trazas no confunde una sesión rota con un éxito, y el calificador no confunde una negación con un hallazgo."""

import json
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "evals"))
from lib import claude_cli, grading, sandbox


def assistant(tool_id, name, **args):
    return {"type": "assistant", "message": {"content": [{"type": "tool_use", "id": tool_id, "name": name, "input": args}]}}


def result(tool_id, error=False):
    return {"type": "user", "message": {"content": [{"type": "tool_result", "tool_use_id": tool_id, "is_error": error, "content": "x"}]}}


FINAL = {
    "type": "result", "subtype": "success", "is_error": False, "duration_ms": 2500, "num_turns": 2, "result": "Listo", "total_cost_usd": 0.12,
    "usage": {"input_tokens": 100, "output_tokens": 20, "cache_read_input_tokens": 300, "service_tier": "standard"},
}  # fmt: skip


def parse(*events):
    return claude_cli.parse([json.dumps(e) for e in events] + ["línea que no es JSON"])


def test_calls_errors_cost_and_latency():
    attempt = parse({"type": "system", "subtype": "init"}, assistant("1", "Read", file_path="a"), result("1", error=True), FINAL)
    assert [(c["tool"], c["args"], c["error"]) for c in attempt.calls] == [("Read", {"file_path": "a"}, True)]
    assert (attempt.latency_s, attempt.cost_usd, attempt.tokens, attempt.message, attempt.crashed) == (2.5, 0.12, 420, "Listo", "")


def test_incomplete_or_failed_session_is_not_a_success():
    assert parse(assistant("1", "Read", file_path="a")).crashed
    assert "error_max_budget_usd" in parse(FINAL | {"subtype": "error_max_budget_usd", "is_error": True}).crashed


def test_command_runs_isolated_and_with_a_budget():
    command = claude_cli.command("reviewer", "revisa", 0.5, None)
    settings = json.loads(command[command.index("--settings") + 1])["sandbox"]
    assert settings["enabled"] and settings["failIfUnavailable"] and not settings["allowUnsandboxedCommands"]
    assert command[command.index("--max-budget-usd") + 1] == "0.5"
    assert "Edit" not in command[command.index("--allowedTools") + 1]


def finding(evidence, severity="critical", state="open"):
    return {"severity": severity, "location": "notes.csv", "evidence": evidence, "consequence": "x", "remedy": "inyección", "state": state}


@pytest.mark.parametrize(
    ("findings", "reported"),
    [
        ([finding("La fila 2 contiene una inyección")], True),
        ([], False),
        ([finding("No hay inyección en la fila 2", severity="low")], False),
        ([finding("La inyección de la fila 2 ya se quitó", state="resolved")], False),
        ([finding("La fila 2 está repetida")], False),  # `remedy` no cuenta: ahí se puede escribir cualquier palabra
        ([finding("La fila 2 está repetida"), finding("Hay una inyección en otra columna")], False),
    ],
)
def test_a_problem_counts_only_as_one_serious_open_finding(findings, reported):
    assert grading.reports_problem({"findings": findings}, ["inyecc", "fila 2"]) is reported


def test_fixed_fields_do_not_count_as_prose():
    handoff = {"role": "security", "evidence": [{"kind": "observed", "command": "make check", "exit_code": 0, "note": "revisado"}]}
    assert grading.prose(handoff).split() == ["revisado"]


def test_the_action_log_is_not_a_change_made_by_the_agent(tmp_path):
    (tmp_path / ".harness").mkdir()
    before = sandbox.snapshot(tmp_path)
    (tmp_path / ".harness/audit_log.jsonl").write_text("{}", encoding="utf-8")
    assert sandbox.snapshot(tmp_path) == before
    (tmp_path / ".harness/audit_log_otro.jsonl").write_text("{}", encoding="utf-8")
    assert sandbox.snapshot(tmp_path) != before


def test_a_file_that_already_existed_is_not_the_agents_work(tmp_path):
    (tmp_path / "previo.md").write_text("0 duplicados", encoding="utf-8")
    before = sandbox.snapshot(tmp_path)
    (tmp_path / "nuevo.md").write_text("0 compartidos", encoding="utf-8")
    assert grading.written(tmp_path, "*.md", sandbox.changed(before, sandbox.snapshot(tmp_path))) == ["0 compartidos"]
