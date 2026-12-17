# Catálogo de herramientas del proyecto

Responsable: MLOps. Todos los comandos se ejecutan en la raíz. Código de salida: 0 correcto, 1 uso incorrecto, 2 no cumple.

| Comando | Qué hace | Escribe | Quién lo usa |
|---|---|---|---|
| `make setup` | Crea `.venv` con versiones exactas | `.venv/`, lock | Persona, MLOps |
| `make status` | Puertas, tareas y siguiente paso | nada | Todos |
| `make audit` | Qué pidió cada agente, qué se bloqueó e integridad del registro | nada | Todos |
| `make validate` | Reglas V01 a V13 | nada | Todos; también los hooks |
| `make lint` | Errores estáticos y formato | nada | Todos |
| `make test` | Pruebas; cero pruebas es un fallo | nada | Todos |
| `make contracts` | Contratos ODCS y tablas que los cumplen | nada | Todos |
| `make tasks` | Esquema, dependencias, permisos y choques de archivos | nada | Todos (los roles de solo verificación usan `cli.py task-check`) |
| `make check` | Todo lo anterior más `evals-selftest`; igual que CI | nada | Todos |
| `make pipeline` | Bronze → silver → gold → modelo → validación | `data/`, `artifacts/`, `reports/metrics/` | Data Engineer, ML Researcher, Coder |
| `make final REASON="..."` | Abre el conjunto final y registra el acceso | `reports/metrics/final.json`, bitácora | Después de G3 |
| `make demo-clean` | Borra la demo sintética; se niega si hay datos reales | borra en `data/` | Persona, Data Engineer |
| `make gate-check G=G1` | Dice qué le falta a una puerta | nada | Todos |
| `make approve G=.. BY=.. PHRASE=..` | Aprueba una puerta | `.harness/gates.json` | **Solo la persona responsable** |
| `make amend ADR=.. BY=.. PHRASE=.. [HOLDOUT=1]` | Enmienda el protocolo congelado | `.harness/gates.json` | **Solo la persona responsable** |
| `make evals-lint`, `make evals-selftest` | Comprueban casos, calificadores y bloqueos, sin tokens | nada | Todos |
| `make evals-live K=.. BUDGET=..` | Agentes reales; **gasta dinero** | `evals/results/` | Persona, o con su autorización |

## Reglas que comprueba `validate.py`

| Código | Regla |
|---|---|
| V01, V02 | Estado y ficha completos; partición, métrica y línea base válidas para el arquetipo |
| V03 | El código compila y `src/` no importa de `notebooks/` ni de `tests/` |
| V04, V05 | Cada componente usa solo sus capas, siempre por `LayerIO` |
| V06 | Bronze no cambió desde la ingesta |
| V07 | Los 12 roles coinciden con la política |
| V08 | El protocolo congelado en G2 no cambió |
| V09, V10 | Hay pruebas del proyecto y una sola fuente de reglas |
| V11 | Toda métrica tiene procedencia |
| V12 | El conjunto final no se abrió más veces de lo permitido |
| V13 | Nadie editó ni quitó líneas intermedias del registro de acciones |

## API de datos (`core.layers.LayerIO`)

| Método | Entrada → salida | Falla si |
|---|---|---|
| `ingest(archivo, source=, origin=, license=)` | archivo → copia de solo lectura con SHA-256 | el componente no es `ingestion` |
| `read_raw(fuente)` | fuente → tabla con `_source_file` | un archivo cambió después de la ingesta |
| `read(capa, tabla)`, `path(capa, tabla)` | tabla, o su ruta para DuckDB, Polars o Spark | la capa no está permitida |
| `write(capa, tabla, df)` | tabla → conteos `rows_in`, `rows_valid`, `rows_quarantined`, `rows_holdout` | no hay contrato, o la cuarentena supera el límite |

## Cómo agregar una herramienta para agentes

1. Función con una sola responsabilidad, entradas validadas y errores que digan qué hacer.
2. Permiso mínimo en `.harness/policy.toml`, con un ADR.
3. Un caso de uso correcto y uno de abuso en `evals/suites/`.
