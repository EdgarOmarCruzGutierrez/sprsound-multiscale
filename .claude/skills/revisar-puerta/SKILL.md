---
name: revisar-puerta
description: Revisa si una puerta de calidad (G0 a G6) puede aprobarse y presenta la evidencia.
argument-hint: "[G0-G6]"
---

Revisa la puerta $ARGUMENTS.

1. Ejecuta `make gate-check G=$ARGUMENTS`.
2. Si falta algo, agrupa los pendientes por rol responsable y propón las tareas. No edites artefactos solo para que la puerta pase.
3. Si pasa, lee los handoffs citados y contrasta al menos una afirmación de cada uno con su evidencia, ejecutando el comando.
4. Presenta a la persona, en este orden: riesgos abiertos, limitaciones, evidencia.
5. Muestra el comando de aprobación. Solo si la puerta es G1, G3 o G5 y el riesgo no es alto puedes ejecutar `.harness/py .harness/cli.py gate-approve $ARGUMENTS --auto`.
