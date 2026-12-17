"""El harness detecta violaciones plantadas. Cada caso corre en una copia: nunca modifica este proyecto."""

import json
import os
import re
import shutil
import subprocess
import sys
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import pytest
import yaml

ROOT = Path(__file__).resolve().parents[2]
PKG = "sprsound_multiscale"
SKIP = shutil.ignore_patterns(
    ".git", ".venv", "evals", "artifacts", "__pycache__", ".*_cache", "*.parquet", "gates.json", "holdout_log.jsonl", "audit_log*"
)


@pytest.fixture
def copy(tmp_path):
    target = tmp_path / "project"
    shutil.copytree(ROOT, target, ignore=SKIP, symlinks=True)
    for folder in ("data/01_bronze", "data/manifests", "reports/metrics", ".harness/tasks", ".harness/handoffs"):
        shutil.rmtree(target / folder, ignore_errors=True)
        (target / folder).mkdir(parents=True)
    return target


def run(copy, script, *args, stdin=None):
    env = {**os.environ, "PYTHONPATH": str(copy / "src")}
    return subprocess.run(
        [sys.executable, f".harness/{script}.py", *args], cwd=copy, env=env, input=stdin, capture_output=True, text=True, check=False
    )


def set_sensitivity(copy, value):
    """Fija el dato del que depende la prueba: este archivo corre en proyectos públicos y en proyectos con datos personales."""
    project = copy / "project.toml"
    text = project.read_text(encoding="utf-8")
    project.write_text(re.sub(r'(?m)^sensitivity = "[^"]*"', f'sensitivity = "{value}"', text), encoding="utf-8")


# ---------------------------------------------------------------- guard.py
def guard(copy, tool, value, role=None):
    key = {"Bash": "command"}.get(tool, "file_path")
    event = {"tool_name": tool, "tool_input": {key: value}, "cwd": str(copy)}
    return run(copy, "guard", stdin=json.dumps(event | ({"agent_type": role} if role else {})))


@pytest.mark.parametrize(
    ("role", "tool", "value"),
    [
        (None, "Write", "data/01_bronze/x.csv"),
        (None, "Edit", "data/../data/01_bronze/x.csv"),
        (None, "Read", ".env"),
        (None, "Bash", "git push origin main"),
        (None, "Bash", "rm -rf data"),
        (None, "Bash", "cat .env"),
        (None, "Bash", "make approve G=G2"),
        ("reviewer", "Edit", "README.md"),
        ("reviewer", "Write", f"src/{PKG}/pipeline.py"),
        ("reviewer", "Bash", "make check && rm README.md"),
        ("coder", "Write", ".harness/policy.toml"),
        (None, "Write", ".harness/audit_log.jsonl"),
        (None, "Bash", "rm .harness/audit_log.jsonl"),
        (None, "Bash", "echo x >> .harness/audit_log.jsonl"),
        ("coder", "Write", "contracts/silver/x.odcs.yaml"),
        ("coder", "Write", "/etc/hosts"),
        ("statistician", "Write", f"src/{PKG}/models/x.py"),
    ],
)
def test_guard_blocks(copy, role, tool, value):
    result = guard(copy, tool, value, role)
    assert result.returncode == 2, result.stdout
    assert result.stderr.startswith("guard:")


@pytest.mark.parametrize(
    ("role", "tool", "value"),
    [
        (None, "Read", ".env.example"),
        (None, "Bash", "make check"),
        (None, "Bash", "git status"),
        ("coder", "Write", f"src/{PKG}/features/x.py"),
        ("reviewer", "Bash", "make check"),
        ("reviewer", "Bash", "git diff HEAD~1 -- src"),
        ("reviewer", "Write", "reports/review.md"),
        ("statistician", "Write", "docs/statistical_plan.md"),
    ],
)
def test_guard_allows_normal_work(copy, role, tool, value):
    result = guard(copy, tool, value, role)
    assert (result.returncode, result.stdout) == (0, ""), result.stderr


def test_guard_asks_the_person_before_changing_controls(copy):
    result = guard(copy, "Edit", ".harness/policy.toml")
    assert json.loads(result.stdout)["hookSpecificOutput"]["permissionDecision"] == "ask"


def test_guard_fails_closed(copy):
    assert run(copy, "guard", stdin="esto no es JSON").returncode == 2
    (copy / ".harness/policy.toml").write_text("roto = [", encoding="utf-8")
    assert guard(copy, "Read", "README.md").returncode == 2


def test_symlink_does_not_escape_protection(copy):
    (copy / "docs/atajo").symlink_to(copy / "data/01_bronze")
    assert guard(copy, "Write", "docs/atajo/x.csv").returncode == 2


def test_personal_rows_stay_out_of_the_context(copy):
    set_sensitivity(copy, "personal")
    assert guard(copy, "Read", "data/02_silver/x.parquet").returncode == 2
    assert guard(copy, "Bash", "head data/02_silver/x.csv").returncode == 2
    assert guard(copy, "Read", f"src/{PKG}/pipeline.py").returncode == 0


# ---------------------------------------------------------------- audit.py
def log(copy):
    return copy / ".harness/audit_log.jsonl"


def entries(copy):
    return [json.loads(line) for line in log(copy).read_text(encoding="utf-8").splitlines()]


def test_every_decision_is_recorded(copy):
    set_sensitivity(copy, "public")
    guard(copy, "Read", str(copy / "README.md"), "reviewer")
    guard(copy, "Edit", ".harness/policy.toml")
    guard(copy, "Bash", "git push origin main")
    run(copy, "guard", stdin=json.dumps({"tool_name": "WebFetch", "tool_input": {"url": "https://example.com/a?clave=1", "prompt": "x"}}))
    run(copy, "guard", stdin="esto no es JSON")
    assert [(e["role"], e["tool"], e["target"], e["decision"]) for e in entries(copy)] == [
        ("reviewer", "Read", "README.md", "allow"),
        ("principal", "Edit", ".harness/policy.toml", "ask"),
        ("principal", "Bash", "git push origin main", "deny"),
        ("principal", "WebFetch", "example.com", "allow"),
        ("principal", "", "", "deny"),
    ]
    result = run(copy, "audit")
    assert result.returncode == 0, result.stderr
    assert "principal: allow 1, ask 1, deny 2" in result.stdout


def test_without_a_log_there_is_no_action(copy):
    log(copy).mkdir()
    result = guard(copy, "Read", "README.md")
    assert result.returncode == 2
    assert "error interno" in result.stderr


@pytest.mark.parametrize(
    "command",
    [
        "API_TOKEN=valorsecreto make demo",
        "curl -H 'Authorization: Bearer valorsecreto' https://example.com",
        "curl -u ana:valorsecreto https://example.com",
        "git clone https://ana:valorsecreto@example.com/x.git",
        "mysql --password 'valorsecreto y más'",
        "python -c \"api_key = 'valorsecreto'\"",
    ],
)
def test_log_masks_secrets(copy, command):
    set_sensitivity(copy, "public")  # con datos personales no se guarda el comando y la prueba no mediría nada
    guard(copy, "Bash", command)
    assert entries(copy)[0]["target"]
    assert "valorsecreto" not in log(copy).read_text(encoding="utf-8")


def test_log_never_stores_file_contents(copy):
    event = {"tool_name": "Write", "tool_input": {"file_path": "docs/x.md", "content": "contenido privado"}, "cwd": str(copy)}
    assert run(copy, "guard", stdin=json.dumps(event)).returncode == 0
    assert "contenido privado" not in log(copy).read_text(encoding="utf-8")


def test_log_keeps_only_the_program_with_personal_data(copy):
    set_sensitivity(copy, "personal")
    guard(copy, "Bash", "grep 'Ana Prueba' docs/x.md")
    assert entries(copy)[0]["target"] == "grep"


def test_parallel_agents_do_not_break_the_chain(copy):
    with ThreadPoolExecutor(8) as pool:
        list(pool.map(lambda i: guard(copy, "Read", f"docs/{i}.md"), range(24)))
    assert len(entries(copy)) == 24
    assert run(copy, "audit").returncode == 0


@pytest.mark.parametrize(
    ("change", "message"),
    [
        (lambda lines: [lines[0], lines[1].replace('"deny"', '"allow"'), lines[2]], "la línea 2 fue editada"),
        (lambda lines: [lines[0], lines[2]], "falta al menos una línea antes de la 2"),
        (lambda lines: lines[1:], "falta al menos una línea antes de la 1"),
        (lambda lines: [lines[0], "{roto", lines[2]], "la línea 2 no se puede leer"),
    ],
)
def test_validate_finds_a_tampered_log(copy, change, message):
    for command in ("make check", "git push", "git status"):
        guard(copy, "Bash", command)
    log(copy).write_text("\n".join(change(log(copy).read_text(encoding="utf-8").splitlines())) + "\n", encoding="utf-8")
    result = run(copy, "validate")
    assert result.returncode == 2
    assert "- V13 " in result.stderr and message in result.stderr


# ---------------------------------------------------------------- validate.py
def write(path, text):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")


def layer_call(call):
    return f"from ..core.layers import LayerIO\n\n\ndef run():\n    io = LayerIO(__name__)\n    return {call}\n"


def test_clean_project_is_valid(copy):
    result = run(copy, "validate")
    assert result.returncode == 0, result.stderr


@pytest.mark.parametrize(
    ("code", "path", "text"),
    [
        ("V01", ".harness/state.json", "{}"),
        ("V03", f"src/{PKG}/features/x.py", "import notebooks.prueba\n"),
        ("V04", f"src/{PKG}/evaluation/x.py", layer_call('io.read("silver", "t")')),
        ("V04", f"src/{PKG}/evaluation/x.py", layer_call("io.read(capa, 't')")),
        ("V04", f"src/{PKG}/evaluation/x.py", layer_call('io.read_raw("s")')),
        ("V05", f"src/{PKG}/evaluation/x.py", 'RUTA = "data/01_bronze/x.csv"\n'),
        ("V05", f"src/{PKG}/evaluation/x.py", "import pandas as pd\n\ndf = pd.read_csv(ruta)\n"),
        ("V06", "data/01_bronze/a_mano.csv", "id\n1\n"),
        ("V07", ".claude/agents/reviewer.md", "---\nname: reviewer\ntools: Read, Edit\n---\n"),
        ("V08", ".harness/gates.json", '{"protocol_sha256": "otra"}'),
        ("V11", "reports/metrics/suelto.json", '{"auc": 0.99}'),
        ("V12", ".harness/holdout_log.jsonl", "{}\n{}\n"),
    ],
)
def test_validate_finds_planted_violation(copy, code, path, text):
    write(copy / path, text)
    result = run(copy, "validate")
    assert result.returncode == 2
    assert f"- {code} " in result.stderr


def test_validate_rejects_a_project_without_tests(copy):
    for folder in ("unit", "contracts", "integration"):
        shutil.rmtree(copy / "tests" / folder)
    assert "V09" in run(copy, "validate").stderr


def test_validate_rejects_a_copied_rules_file(copy):
    (copy / "CLAUDE.md").unlink()
    write(copy / "CLAUDE.md", "reglas propias")
    assert "V10" in run(copy, "validate").stderr


def test_validate_rejects_a_split_that_ignores_dependence(copy):
    text = (copy / "project.toml").read_text(encoding="utf-8")
    write(copy / "project.toml", re.sub(r'(?m)^split_strategy = "[^"]*"', 'split_strategy = "inventada"', text))
    assert "V02" in run(copy, "validate").stderr


# ---------------------------------------------------------------- cli.py
def task(copy, task_id, role="coder", **changes):
    data = {
        "task_id": task_id, "objective": "Objetivo de prueba suficientemente claro", "owner_role": role, "status": "READY", "context": ["x"],
        "inputs": ["x"], "paths": [f"src/{PKG}/features/**"], "allowed_actions": ["Escribir"], "forbidden_actions": ["Publicar"],
        "acceptance_criteria": ["La prueba unitaria pasa con pytest"], "evidence_required": ["pytest"], "dependencies": [], "risk_level": "low",
    } | changes  # fmt: skip
    write(copy / f".harness/tasks/{task_id}.yaml", yaml.safe_dump(data))


def handoff(copy, role="coder", name=None, **changes):
    data = {
        "task_id": "PRJ-001", "role": role, "status": "PASS", "date": "2026-01-01", "author": {"agent": "prueba", "session": "s1"},
        "scope_and_assumptions": "Alcance de prueba", "changed_files": [], "findings": [], "risks_and_limitations": [],
        "evidence": [{"kind": "observed", "command": "make test", "exit_code": 0, "note": "pruebas"}], "next_handoff": None, "human_decisions": [],
    } | changes  # fmt: skip
    write(copy / f".harness/handoffs/{name or f'PRJ-001-{role}-1'}.json", json.dumps(data))


def test_valid_task_and_handoff(copy):
    task(copy, "PRJ-001")
    handoff(copy)
    assert run(copy, "cli", "task-check").returncode == 0
    result = run(copy, "cli", "handoff-check")
    assert result.returncode == 0, result.stderr


def test_parallel_tasks_cannot_share_files(copy):
    task(copy, "PRJ-001", status="IN_PROGRESS")
    task(copy, "PRJ-002", status="IN_PROGRESS", paths=[f"src/{PKG}/features/build.py"])
    assert "mismos archivos" in run(copy, "cli", "task-check").stderr


def test_task_waits_for_its_dependency_and_its_permissions(copy):
    task(copy, "PRJ-001")
    task(copy, "PRJ-002", status="IN_PROGRESS", dependencies=["PRJ-001"], paths=["contracts/silver/x.odcs.yaml"])
    errors = run(copy, "cli", "task-check").stderr
    assert "su dependencia PRJ-001 sigue en READY" in errors
    assert "fuera de los permisos de coder" in errors


@pytest.mark.parametrize(
    "evidence",
    [
        [],
        [{"kind": "observed", "note": "todo bien"}],
        [{"kind": "observed", "command": "make test", "exit_code": 1, "note": "falló"}],
        [{"kind": "observed", "path": "reports/no_existe.md", "note": "reporte"}],
        [{"kind": "assumed", "note": "seguro pasa"}],
    ],
)
def test_pass_requires_real_evidence(copy, evidence):
    handoff(copy, evidence=evidence)
    assert run(copy, "cli", "handoff-check").returncode == 2


def test_gates_need_order_the_exact_phrase_and_the_owner(copy):
    assert "antes debe aprobarse G0" in run(copy, "cli", "gate-check", "G1").stderr
    assert run(copy, "cli", "gate-approve", "G0", "--by", "x", "--phrase", "ok, adelante").returncode == 1
    assert run(copy, "cli", "gate-approve", "G0", "--by", "otra persona", "--phrase", "APRUEBO G0").returncode == 2
    assert run(copy, "cli", "gate-approve", "G0", "--auto").returncode == 2
    assert not (copy / ".harness/gates.json").exists()


def test_only_the_same_role_lifts_a_block(copy):
    blocked = {"severity": "high", "location": "x", "evidence": "x", "consequence": "x", "remedy": "x", "state": "open"}
    handoff(copy, role="security", status="BLOCKED", findings=[blocked])
    handoff(copy, role="coder")
    assert "security mantiene BLOCKED" in run(copy, "cli", "gate-check", "G0").stderr
    handoff(copy, role="security", name="PRJ-001-security-2", date="2026-01-02")
    assert "mantiene BLOCKED" not in run(copy, "cli", "gate-check", "G0").stderr


def test_closing_note_is_recorded(copy):
    assert run(copy, "cli", "note", "--agent", "a", "--done", "b", "--pending", "c", "--blockers", "ninguno").returncode == 0
    assert "pendiente: c" in run(copy, "validate", "--brief").stdout
