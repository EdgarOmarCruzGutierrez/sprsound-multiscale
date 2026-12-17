# Tablero

Las tareas viven en `.harness/tasks/<ID>.yaml` (una por archivo, con esquema). Para verlas: `make status`.
Este archivo guarda solo lo que no cabe en una tarea: decisiones de la persona responsable.

## Ciclo

`BACKLOG → READY → IN_PROGRESS → REVIEW → APPROVED → DONE`. Auxiliares: `BLOCKED`, `NEEDS_OWNER_DECISION`.

| Transición | Evidencia exigida |
|---|---|
| BACKLOG → READY | Alcance, archivos, dependencias y criterios definidos |
| READY → IN_PROGRESS | Dependencias aprobadas y sin choque de archivos (`make tasks`) |
| IN_PROGRESS → REVIEW | Handoff válido del autor y `make check` en verde |
| REVIEW → APPROVED | Revisión independiente sin hallazgos critical o high abiertos |
| APPROVED → DONE | Cambio integrado |

## Decisiones

| ID | Fecha | Pregunta | Decisión | Quién |
|---|---|---|---|---|
