# sprsound-multiscale

¿Las características acústicas multiescala mejoran la clasificación de sonidos respiratorios pediátricos, en especial los discontinuos (crepitantes), en pacientes no vistos, frente a las 62 características espectrales convencionales?

> **Estado:** en desarrollo. Los datos y métricas incluidos al crear el proyecto son una **demo sintética**, no resultados.

## Resultado
PENDIENTE: una oración con la cifra, su intervalo, la línea base y la ruta del archivo en `reports/metrics/`.

## Cómo ejecutarlo
```bash
make setup
make check
make pipeline
```

## Dónde está cada cosa
| Ruta | Contenido |
|---|---|
| `project.toml` | Pregunta, tipo de proyecto, datos y protocolo de evaluación |
| `docs/` | Plan, arquitectura, plan estadístico, tarjeta de datos, decisiones y catálogo de herramientas (`docs/tools.md`) |
| `contracts/` | Contrato de cada tabla (ODCS v3.2.0) |
| `src/sprsound_multiscale/` | Código por capa; `core/` hace cumplir las reglas |
| `AGENTS.md`, `agents/`, `.harness/`, `.claude/` | Reglas, roles y controles para agentes |
| `evals/` | Evaluación de los agentes |

## Datos y licencia
PENDIENTE: fuente, periodo, licencia y cómo obtenerlos. Detalle en `docs/data_card.md`.

## Limitaciones
PENDIENTE

## Uso de IA
PENDIENTE: qué hicieron los agentes y qué decidió y verificó cada persona.
