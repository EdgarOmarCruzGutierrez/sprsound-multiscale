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
| D-01 | 2026-12-17 | ¿Qué entrega de SPRSound se usa? | Solo BioCAS2022, para que sea comparable | EdgarOmarCruzGutierrez |
| D-02 | 2026-12-17 | ¿Se aceptan ADR-001 (particiones) y ADR-002 (bronze)? | Sí, ambas | EdgarOmarCruzGutierrez |
| D-03 | 2026-12-18 | ¿Cuándo se retira el contrato gold de la demo? | En el trabajo de SPR-009, no antes. `ml_researcher` no puede escribir en `contracts/`: hace falta una tarea previa de otro rol (sin crear) | EdgarOmarCruzGutierrez |
| D-04 | 2026-12-18 | ¿Qué papel tiene la prueba intra? | Resultado secundario, rotulado "pacientes ya vistos" (ADR-001, enmienda 1) | EdgarOmarCruzGutierrez |
| D-05 | 2026-12-18 | ¿Qué se hace con la grabación repetida `41279835_14.1_0_p1_2050`? | Se excluye de la evaluación; la copia de train se conserva (ADR-001, enmienda 1) | EdgarOmarCruzGutierrez |
| D-06 | PENDIENTE | Las diez decisiones del protocolo G2 (`docs/statistical_plan.md`, sección 14) | **Sin decidir.** Las recomendaciones del plan no están aceptadas todavía | por responder: EdgarOmarCruzGutierrez |
| D-07 | PENDIENTE | ¿Se evaluaron variantes multiescala en inter fuera de este repositorio? | **Sin respuesta.** Si ocurrió, se declara en el protocolo | por responder: EdgarOmarCruzGutierrez |
