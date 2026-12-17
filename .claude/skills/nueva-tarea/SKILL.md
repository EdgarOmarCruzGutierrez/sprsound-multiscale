---
name: nueva-tarea
description: Crea un brief de tarea completo y válido para un rol.
argument-hint: "[objetivo]"
---

Crea una tarea para: $ARGUMENTS

1. Elige el rol con la tabla "Roles and routing" de `AGENTS.md`. Un cambio pequeño no necesita más de tres roles: coder, tester, reviewer.
2. Ejecuta `.harness/py .harness/cli.py task-new <ID> <rol> "<objetivo>"`, con `--gate` si la tarea aporta a una puerta.
3. Completa el YAML. Cada criterio de aceptación debe decir **qué se observa y con qué comando**. `paths` lista los archivos que puede escribir y debe caber en los permisos del rol.
4. Si otra tarea `IN_PROGRESS` escribe los mismos archivos, agrega la dependencia en lugar de trabajar en paralelo.
5. Cambia `status` a `READY` y ejecuta `make tasks`.
