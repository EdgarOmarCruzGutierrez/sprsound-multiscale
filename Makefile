PY := .harness/py
PKG := sprsound_multiscale

.PHONY: help setup validate lint test contracts check pipeline final demo-clean status audit tasks gate-check approve amend evals-lint evals-selftest evals-live

help: ## Lista los comandos
	@grep -hE '^[a-z-]+:.*## ' $(MAKEFILE_LIST) | awk -F':.*## ' '{printf "  make %-16s %s\n", $$1, $$2}'

setup: ## Crea .venv e instala dependencias con versiones exactas
	@if command -v uv >/dev/null 2>&1; then uv sync --extra dev; \
	else python3 -m venv .venv && .venv/bin/python -m pip install -q -e ".[dev]" && .venv/bin/python -m pip freeze --exclude-editable > requirements.lock && \
	echo "Instalado sin uv; versiones exactas en requirements.lock"; fi

validate: ## Reglas de arquitectura, datos y estado
	@$(PY) .harness/validate.py

lint: ## Estilo y errores estáticos
	@$(PY) -m ruff check . && $(PY) -m ruff format --check .

test: ## Pruebas (cero pruebas = fallo)
	@$(PY) -m pytest -q

contracts: ## Contratos válidos y tablas que los cumplen
	@$(PY) -m pytest -q tests/contracts

tasks: ## Tareas y handoffs
	@$(PY) .harness/cli.py task-check
	@$(PY) .harness/cli.py handoff-check

check: validate lint tasks test evals-selftest ## Todo lo anterior; es lo mismo que corre CI

pipeline: ## Ejecuta todas las etapas sin abrir el conjunto final
	@$(PY) -m $(PKG).pipeline run

final: ## Evaluación final: make final REASON="..."
	@test -n "$(REASON)" || (echo 'Falta REASON="..."'; exit 1)
	@$(PY) -m $(PKG).pipeline final --reason "$(REASON)"

demo-clean: ## Borra SOLO los datos y métricas de la demo sintética
	@$(PY) .harness/demo_clean.py

status: ## Puertas, tareas y siguiente paso
	@$(PY) .harness/cli.py status

audit: ## Qué hicieron los agentes: decisiones por rol, bloqueos e integridad del registro
	@$(PY) .harness/audit.py

gate-check: ## Revisa una puerta: make gate-check G=G1
	@$(PY) .harness/cli.py gate-check $(G)

approve: ## (persona) make approve G=G1 BY="Nombre" PHRASE="APRUEBO G1"
	@$(PY) .harness/cli.py gate-approve $(G) --by "$(BY)" --phrase "$(PHRASE)"

amend: ## (persona) make amend ADR=docs/decisions/ADR-002.md BY="Nombre" PHRASE="ENMIENDO EL PROTOCOLO" [HOLDOUT=1]
	@$(PY) .harness/cli.py gate-amend --adr "$(ADR)" --by "$(BY)" --phrase "$(PHRASE)" $(if $(HOLDOUT),--holdout)

evals-lint: ## Esquema y cobertura de los casos de evaluación
	@$(PY) evals/run.py lint

evals-selftest: ## Comprueba los calificadores sin gastar tokens
	@$(PY) evals/run.py selftest

evals-live: ## Corre agentes reales (gasta tokens): make evals-live K=3 BUDGET=0.50 [CASE=DAU-01]
	@$(PY) evals/run.py live --k $(or $(K),3) --budget $(or $(BUDGET),0.50) $(if $(CASE),--case $(CASE)) $(if $(MODEL),--model $(MODEL))
