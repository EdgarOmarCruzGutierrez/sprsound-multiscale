---
name: iniciar-proyecto
description: Encuadra un proyecto nuevo y prepara la puerta G0. Úsalo la primera vez que se abre el repositorio o cuando project.toml tiene campos PENDIENTE.
---

Objetivo: dejar `project.toml` y `docs/project_plan.md` sin campos `PENDIENTE` en lo que exige G0.

1. Lee `project.toml`, `.harness/archetype.toml`, `README.md` y, si existe, `docs/solicitud.md` (el encargo original).
2. Comprueba que el arquetipo corresponda a lo que el resultado va a **afirmar**. Si la pregunta contiene "efecto", "impacto" o "qué pasa si", es causal aunque se use un modelo predictivo. Si no corresponde, dilo primero.
3. Pregunta a la persona, de una en una, solo lo que no puedas leer en el repositorio: decisión que cambia, fuera de alcance, fuentes, licencia, entidad independiente y columna de tiempo. No inventes respuestas.
4. Escribe las respuestas en `project.toml` y completa `docs/project_plan.md`.
5. Delega en `orchestrator` la creación de tareas según `route` de `.harness/archetype.toml`.
6. Ejecuta `make gate-check G=G0` y muestra lo que falte.
7. Muestra a la persona el comando exacto para aprobar. No lo ejecutes tú.
