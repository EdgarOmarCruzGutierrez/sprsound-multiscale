---
name: cerrar-sesion
description: Cierra la sesión de trabajo y deja el estado listo para que otra persona o agente continúe.
---

1. Ejecuta `make check` y `git status`. Si algo falla, regístralo como bloqueo; no lo ocultes.
2. Actualiza el `status` de las tareas que cambiaron.
3. Ejecuta `.harness/py .harness/cli.py note --agent "<herramienta y modelo>" --done "..." --pending "..." --blockers "..."`. Escribe para alguien que no vio esta sesión: rutas y comandos exactos.
4. Informa: qué se hizo, qué no se hizo y qué sigue. No hagas commit ni push sin confirmación.
