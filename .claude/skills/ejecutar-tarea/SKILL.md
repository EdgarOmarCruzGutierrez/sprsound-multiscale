---
name: ejecutar-tarea
description: Ejecuta una tarea READY delegándola en su rol y verifica el handoff.
argument-hint: "[ID de tarea]"
---

Ejecuta la tarea $ARGUMENTS.

1. Lee `.harness/tasks/$ARGUMENTS.yaml`. Si no está en `READY` o una dependencia no está `APPROVED` o `DONE`, detente e informa.
2. Cambia `status` a `IN_PROGRESS` y ejecuta `make tasks` para descartar colisiones.
3. Delega en el subagente cuyo nombre es `owner_role`. Pásale el ID de la tarea y la ruta del brief, no tu interpretación.
4. Cuando termine, **no confíes en su resumen**: ejecuta `make tasks` y `make check`, y revisa `git diff`.
5. Si es una implementación, delega después en `tester` y en `reviewer`. Cada uno es un subagente nuevo, sin el contexto del autor.
6. `CHANGES_REQUESTED`: devuelve los hallazgos al autor, máximo dos vueltas; a la tercera, pregunta a la persona. `BLOCKED`: detente e informa.
7. Actualiza `status` e informa: qué se hizo, qué no y qué sigue.
