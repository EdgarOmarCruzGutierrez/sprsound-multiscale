---
name: trabajo-paralelo
description: Organiza a dos o más agentes trabajando a la vez sin colisiones, con worktrees y archivos de propiedad disjunta.
argument-hint: "[tareas]"
---

Organiza el trabajo en paralelo de: $ARGUMENTS

1. Conviene solo si las tareas no comparten archivos ni dependen entre sí. Compruébalo: pon ambas en `IN_PROGRESS` y ejecuta `make tasks`. Si hay choque, hazlas en secuencia.
2. Escribe en un ADR la interfaz entre las partes (esquema, contrato de datos o función) y congélala. Durante el paralelo solo admite cambios que agreguen.
3. Un worktree y una rama por agente: `git worktree add ../<proyecto>-<tarea> -b feat/<tarea>`. Nunca dos agentes en la misma carpeta.
4. Nombra un integrador. Solo él escribe `.harness/state.json` y `TASKS.md`. Los demás entregan su handoff.
5. Si un agente necesita un cambio en archivos ajenos, lo pide en `next_handoff`; no lo edita.
6. Al integrar: una rama a la vez, `make check` después de cada una, y revisión del resultado combinado.
