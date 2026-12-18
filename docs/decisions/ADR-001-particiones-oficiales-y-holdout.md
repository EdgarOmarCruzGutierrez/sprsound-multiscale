# ADR-001: particiones oficiales de SPRSound, pliegues de CV anidada y una sola apertura del conjunto final

- **Fecha y autor:** 2026-12-17, Architect (SPR-002)
- **Estado:** aceptada por EdgarOmarCruzGutierrez en el chat de la sesión principal, 2026-12-17. El número de pliegues y la estratificación siguen abiertos: los decide el statistician en SPR-006 (G2). Enmienda 1 aprobada por el responsable el 2026-12-18 (al final)
- **Tipo:** arquitectura

## Contexto
1. SPRSound trae una prueba oficial dividida en intra (pacientes ya vistos) e inter (pacientes nuevos). La regla dura 2
   de `AGENTS.md` prohíbe modificar las particiones oficiales.
2. `core.splits.group_split` crea `test` por hash de la clave (observado en `src/sprsound_multiscale/core/splits.py`).
   Usarlo reasignaría la prueba oficial.
3. `LayerIO.write` separa en `gold/_holdout/<tabla>.parquet` las filas con `split == "test"`, **por tabla**
   (observado en `core/layers.py`, líneas 159-162).
4. `open_holdout(tabla, motivo)` registra una línea en `.harness/holdout_log.jsonl` **por llamada**, antes de leer, y
   falla cuando las líneas llegan a `holdout_max_accesses` (más enmiendas). En `project.toml`, `holdout_max_accesses = 1`
   (observado en `core/holdout.py`, líneas 34-41).
5. Datos de la fuente, observados en bronze (commit `bca1e514…`): train 1,949 grabaciones de 251 pacientes; inter 355
   grabaciones de 41 pacientes, ninguno en train ni en intra; intra 379 grabaciones de 162 pacientes, **todos** también
   en train. Grabaciones: `docs/data_pipeline.md` sección 3 (SPR-003); pacientes: recalculados por código por el
   revisor (handoff SPR-002-reviewer-1). Coinciden con las salidas del notebook de antecedentes.
6. El plan exige CV anidada por paciente (5 × 3 en los antecedentes) y que todos los experimentos usen las mismas
   particiones guardadas.

## Opciones

### A. Cómo se marca la prueba oficial
| Opción | A favor | En contra |
|---|---|---|
| **A1. Una tabla gold con todas las variantes; `split = "test"` para intra e inter; columna `subconjunto`** (elegida) | Un solo archivo en `_holdout` ⇒ una sola llamada a `open_holdout` ⇒ 1 acceso = `holdout_max_accesses`. Intra e inter se separan después de abrir, con `subconjunto` | Agregar una variante obliga a reconstruir la tabla completa (barato: ≈ 9,089 filas). Todas las variantes deben existir antes de G4 |
| A2. Una tabla gold por variante (base62, ms04, …, multiescala) | Tablas pequeñas e independientes | Hasta 7 archivos en `_holdout` ⇒ 7 aperturas > 1. Exigiría 6 enmiendas o subir el límite |
| A3. Tablas separadas para intra e inter | Separación física | 2 aperturas > 1 |
| A4. Subir `holdout_max_accesses` | Ningún cambio de código | Debilita el control que impide elegir con la prueba; es un cambio del protocolo que solo puede aprobar la persona |
| A5. `group_split` sobre todo SPRSound | Ya implementado | Reasigna la prueba oficial (regla dura 2) y rompe la comparación con la literatura |

### B. Cómo se divide el train oficial
| Opción | A favor | En contra |
|---|---|---|
| **B1. Sin `validation` fija: pliegues de CV anidada por paciente guardados en `gold/particiones`** (elegida) | Usa los 251 pacientes para estimar y para elegir; es el protocolo del plan; una tabla y un hash por todas las variantes | La tabla depende de K_ext y K_int; si G2 los cambia antes de crearla, cambian las columnas |
| B2. `validation` fija con `group_split` dentro del train (por ejemplo 20 % ≈ 50 pacientes) más CV en el resto | Compatible con el `evaluation.run` de la plantilla | Una estimación más, con ≈ 50 pacientes y pocos con Discontinuo: intervalo ancho; duplica el papel de la CV externa; el plan no la pide |
| B3. Pliegues recalculados en cada corrida con semilla fija | Ninguna tabla extra | Depende de la versión de scikit-learn y del orden de las filas; no deja evidencia de que todas las variantes usaron los mismos pliegues |

## Decisión

### Columna `split` en `gold/eventos_caracteristicas`
| `particion_oficial` | `subconjunto` | `split` | Dónde queda |
|---|---|---|---|
| `train` | nulo | `train` | `gold/eventos_caracteristicas.parquet` |
| `test` | `inter` | `test` | `gold/_holdout/eventos_caracteristicas.parquet` |
| `test` | `intra` | `test` | `gold/_holdout/eventos_caracteristicas.parquet` |

- El dominio de `split` en el contrato gold es `train`/`test`. `validation` no se usa.
- `group_split` no se usa. `assert_disjoint(df, "id_paciente")` se aplica a las filas de train e inter; intra queda
  fuera porque comparte pacientes con train por diseño de la fuente.
- Las filas excluidas por G2 (`incluido = False`) también se guardan, con su motivo, para que los conteos sean auditables;
  `models` y `evaluation` filtran por `incluido`.

### Pliegues del train oficial: `gold/particiones`
1. Grano: un paciente del train oficial. Columnas: `id_paciente`, `pliegue_externo` (0..K_ext-1) y
   `pliegue_interno_e{k}` para cada `k` (−1 si el paciente está en el pliegue externo `k`).
2. Asignación propuesta: `StratifiedGroupKFold(K_ext, shuffle=True, random_state=seed)` sobre los eventos incluidos del
   train oficial, con grupo `id_paciente` y estratos `clase`. Para cada `k`, el mismo procedimiento con K_int sobre los
   pacientes fuera de `k`. K_ext = 5, K_int = 3 (antecedentes) y la estratificación los ratifica o cambia SPR-006 antes de
   crear la tabla.
3. La tabla no tiene columna `split`: `LayerIO.write` no le crea `_holdout` y ninguna fila de prueba entra.
4. Se crea una vez (SPR-009). En corridas posteriores, `features/particiones.py` recalcula y **falla** si el resultado
   difiere de la tabla guardada. SPR-010 la lee y no la reescribe.
5. Cada archivo de métricas lleva `particiones_sha256` (el hash de `gold/particiones` en `data/manifests/tables.json`).

### Cuántas aperturas implica
| Momento | Llamadas a `open_holdout` | Acumulado |
|---|---|---|
| SPR-009 y SPR-010 (CV anidada, solo train) | 0 | 0 |
| `make final` → `evaluation.run_final(reason)` en G4 | 1, sobre `eventos_caracteristicas`; devuelve intra e inter de todas las variantes | 1 |
| Límite | `holdout_max_accesses = 1` | 1 ≤ 1 |

Condiciones para que siga siendo 1:
1. La lista de variantes y modelos que llegan a la prueba la congela G2, y todos los modelos finales existen antes de
   `make final`. `run_final` comprueba que existen y cargan **antes** de llamar a `open_holdout`, porque el acceso se
   registra al abrir aunque después falle algo.
2. `run_final` evalúa intra e inter y todas las variantes en la misma llamada y escribe `reports/metrics/final.json` una
   vez. La figura de la prueba inter lee ese archivo; no vuelve a abrir el conjunto final.
3. `run_final` se prueba antes de G4 con gold sintético **solo en la carpeta temporal de pruebas** (`DS_PROJECT_ROOT`
   apuntando a un directorio temporal cuyo bronze es todo sintético). Ahí `is_demo()` es verdadero y la apertura no se
   cuenta. En el repositorio real `is_demo()` es falso, porque bronze ya contiene SPRSound (`synthetic = false`): ahí
   cualquier llamada a `run_final` u `open_holdout`, incluida una prueba, consume el único acceso (y antes de G3 falla).
4. Cualquier variante agregada después de abrir (por ejemplo, la rama wavelet de SPR-011) necesita una enmienda firmada
   por la persona (`make amend ... HOLDOUT=1`) y se reporta como análisis posterior a la apertura.

## Consecuencias
- Se pierde la posibilidad de evaluar una variante en la prueba sin reconstruir la tabla y sin una enmienda. Es el
  objetivo: impedir la selección con la prueba.
- `evaluation.run` de la plantilla, que lee `split == "validation"`, se reemplaza por la CV anidada (SPR-009).
- SPR-009 debe ajustar su criterio "ningún id_paciente cruza particiones": se cumple para train frente a inter, no para
  intra.
- Reversión: si G2 cambia K_ext o K_int después de crear `gold/particiones`, se borra la tabla con autorización, se
  recrea y se repiten todas las corridas de CV; las métricas anteriores quedan invalidadas por su `particiones_sha256`.
  No se ha visto ningún resultado de la prueba al proponer esta decisión.

## Enmienda 1 (2026-12-18): papel de intra y grabación repetida
- **Aprobada por:** EdgarOmarCruzGutierrez, en el chat de la sesión principal, 2026-12-18.
- **Origen:** hallazgos high de SPR-005 (`.harness/handoffs/SPR-005-data_auditor-1.json`, `reports/data_integrity.md`).
- **Momento:** antes de congelar el protocolo (G2) y de abrir el conjunto final.

1. **Intra es un resultado secundario.** Se conserva con `split = "test"` y `subconjunto = "intra"`, porque así la
   publica la fuente. Todo número, tabla o figura de intra se rotula "pacientes ya vistos": sus 162 pacientes están en
   train. No sustenta afirmaciones sobre pacientes nuevos, no se promedia ni se combina con inter y no se usa para
   elegir variantes ni modelos. La métrica principal se calcula solo en inter.
2. **La grabación de intra `41279835_14.1_0_p1_2050` se excluye de la evaluación.** Su WAV es idéntico
   (SHA-256 `2ef5c2f392a4…`) al de `41279835_14.1_0_p1_2945`, de train, y sus anotaciones son distintas. En `features`,
   sus eventos llevan `incluido = False` y `motivo_exclusion = "audio_duplicado_en_train"`. La copia de train se
   conserva. Bronze, silver y la partición oficial no se modifican.
3. **Consecuencia:** el resultado de intra se calcula con una grabación menos que la prueba oficial; se declara al
   compararlo con resultados publicados.
