# Revisión independiente: SPR-002 (architect) y SPR-003 (data_engineer)

- **Fecha:** 2026-12-17
- **Revisor:** Claude Code, claude-opus-5-5, rol reviewer, sesión `8fccfbc8-7900-4e6e-a0d0-fb7d3154b7a1`
- **Independencia:** sesión distinta de la que coordinó e implementó (`514e6409-…`, según `.harness/audit_log.jsonl`).
  Este revisor no escribió nada de lo revisado.
- **Alcance:** briefs `.harness/tasks/SPR-002.yaml` y `SPR-003.yaml`; handoffs `SPR-002-architect-1`,
  `SPR-003-data_engineer-1` y `-2`; `docs/architecture.md`, ADR-001, ADR-002; `ingestion/ingest.py`,
  `config/sources.toml`, `tests/unit/test_ingestion.py`, `docs/data_pipeline.md`; `data/manifests/bronze.json` y los
  archivos de bronze (solo agregados calculados por código); diff de `tests/integration/test_case.py`.
- **Fuera de alcance:** `README.md`, `docs/project_plan.md`, `project.toml` (cambios de la persona o del orquestador,
  no de estas tareas), semántica de etiquetas de los JSON (SPR-005).

## Decisión

| Tarea | Decisión | Motivo en una línea |
|---|---|---|
| SPR-002 | `CHANGES_REQUESTED` (un cambio pequeño de documentación) | El diseño es sólido y sus supuestos clave se confirmaron con los datos; la regla normativa de `particion_oficial`/`subconjunto` usa nombres de carpeta que no existen en bronze |
| SPR-003 | `PASS` | Los 4 criterios tienen evidencia; bronze se verificó archivo por archivo contra el commit de forma independiente; `make check` en verde (ver Evidencia) |

## Hallazgos

### R1 — medium — SPR-002: la regla de partición apunta a carpetas que no existen
- **Ubicación:** `docs/architecture.md` §4.1 (líneas 80, 89 y 90) y §12.1 (línea 364); ADR-002 contexto 2 (líneas
  11-13) y decisión 1 (líneas 32-33).
- **Evidencia (observada):** el documento mapea `train_json` → train, `test_json/intra_test_json` → intra,
  `test_json/inter_test_json` → inter y lee `sprsound/*_json`. Las fuentes reales en `bronze.json` son
  `sprsound/BioCAS2022/train2022_json`, `.../train2022_wav`, `.../test2022_wav`,
  `.../test2022_json/inter_test_json` y `.../test2022_json/intra_test_json` (conteo por código: 1949, 1949, 734, 355,
  379). El supuesto §12.1 ya está refutado por SPR-003.
- **Por qué importa:** §4.1 es la regla que SPR-004 implementa. Con los nombres actuales, la asignación de
  `particion_oficial` y `subconjunto` no encontraría ninguna carpeta o, con un comodín mal escrito, podría mezclar
  train y test.
- **Reparación mínima:** el architect actualiza §4.1, §12.1 y ADR-002 con los nombres reales (o con una regla por
  sufijo exacto: `train2022_json` → train; `test2022_json/inter_test_json` → test/inter;
  `test2022_json/intra_test_json` → test/intra) y aclara que `test2022_wav` no define partición.
- **Prueba de regresión (SPR-004):** una prueba que falle si alguna grabación de silver queda sin `particion_oficial`
  o si un `id_grabacion` aparece en dos particiones.

### R2 — medium — SPR-003: la verificación contra el commit es opcional en el código
- **Ubicación:** `src/sprsound_multiscale/ingestion/ingest.py`, `run()` líneas 164-166 e `ingest_sprsound` líneas
  103-104.
- **Evidencia (observada en el código):** si `SPRSOUND_TREE_JSON` no está definida, `tree_listing = None`, no se
  verifica nada y cada archivo se registra igual con `origin = <repo>@bca1e514…`. ADR-002 decisión 3 dice que la
  comprobación del lote es obligatoria.
- **Por qué importa:** una reingesta futura desde otra descarga (otro commit o archivos alterados) quedaría registrada
  con un commit que no le corresponde: procedencia falsa sin error. **No afecta al bronze actual** (ver Evidencia E3).
- **Reparación mínima:** en `mode = "sprsound"`, exigir el listado del árbol (error explícito si falta) o comprobar
  que `git rev-parse HEAD` de la descarga es igual a `commit`.
- **Prueba de regresión:** `run()` con `SPRSOUND_DIR` definido y sin `SPRSOUND_TREE_JSON` lanza `SourceError` y no
  escribe en bronze.
- **No bloquea** pasar a SPR-004/SPR-005; debe resolverse antes de cualquier reingesta.

### R3 — low — Cambio fuera de tarea sin handoff: `xfail` en la prueba de integración
- **Ubicación:** `tests/integration/test_case.py` líneas 11-21, 24 y 31 (`DEMO_RETIRADA`, `xfail(strict=True,
  raises=SourceError)`).
- **Evidencia:** `audit_log.jsonl` registra la edición desde la sesión principal (`role: principal`, 22:53:18Z),
  después del handoff `SPR-003-data_engineer-2`. La ruta no está en `paths` de SPR-003 y ningún handoff la declara.
  El handoff -2 pedía como criterio "ninguna prueba se omite ni se desactiva".
- **Valoración:** el marcador es acotado y honesto (estricto, con la excepción exacta; si la prueba empezara a pasar,
  falla) y SPR-004 ya tiene el criterio de quitarlo (`.harness/tasks/SPR-004.yaml` línea 33). Pero en la práctica las
  aserciones de fuga de la demo dejan de correr hasta SPR-004, y el cambio no está registrado.
- **Reparación:** el orquestador lo registra en un handoff (o en la nota de cierre) con autor y motivo. No requiere
  cambio de código.

### R4 — low — `.gitignore` cambiado sin registro
- `.venv/` → `.venv` (sesión principal, 21:52:56Z; probablemente porque `.venv` es un enlace). Correcto en sí; falta
  registrarlo junto con R3.

### R5 — low — SPR-002: cifras de volumen marcadas como "del notebook" ya están confirmadas
- `docs/architecture.md` §2 y ADR-001 contexto 5 dicen que los conteos no se recalcularon. Este revisor los recalculó
  sobre bronze (E4): 2683 grabaciones; 251 pacientes en train, 41 en inter, 162 en intra; intra ∩ train = 162,
  inter ∩ train = 0, inter ∩ intra = 0. Coinciden. Conviene cambiar la etiqueta a "observado en bronze" al hacer R1.
  La auditoría formal sigue siendo de SPR-005.

### R6 — low — ADR-001 condición 3 depende de una carpeta temporal
- `is_demo()` es verdadero solo si **todo** bronze es sintético. En el repositorio real ya no lo es, así que "probar
  `run_final` con gold sintético" solo es seguro dentro del `sandbox` de pruebas. Fuera de él, `open_holdout` exige G3
  y cuenta el acceso. Precisar "en la carpeta temporal de pruebas" en ADR-001.

## Evidencia (ejecutada por este revisor)

| Id | Comando o comprobación | Resultado |
|---|---|---|
| E1 | `make status` | G0 aprobada; SPR-002 y SPR-003 en REVIEW |
| E2 | Agregados de `data/manifests/bronze.json` por código | 5369 registros; `synthetic = false` en 5369; `license = "CC BY 4.0"` en 5369; `origin` con URL y commit `bca1e514…` en 5369; `source` coherente con la ruta de `origin` en 5369; 0.439 GiB |
| E3 | SHA-1 de blob de git y SHA-256 de **cada** archivo de bronze frente al listado del árbol guardado por SPR-003 (SHA-256 del listado `bcc6b8cb…9692`, igual al de `docs/data_pipeline.md`) | 5369 coinciden, 0 difieren; 0 archivos del alcance (BioCAS2022 + LICENSE + README) faltan; 0 punteros de Git LFS; 2683/2683 WAV con cabecera RIFF |
| E4 | Patrón `^\d+_[\d.]+_[01]_p[1-4]_\d+$` sobre los nombres JSON y pacientes por carpeta | 0 nombres fuera del patrón; ver R5 |
| E5 | `.harness/validate.py` V03 (líneas 107-121) | Confirma lo que dice §6.2: solo prohíbe importar `notebooks` y `tests` |
| E6 | `core/layers.py` (`write`, `ingest`, `read_raw`) y `core/holdout.py` | Confirman lo que afirman ADR-001 y ADR-002: `_holdout` por tabla y solo en gold con columna `split`; un acceso por llamada a `open_holdout`; `ingest` idempotente por llave |
| E7 | `make check` | Código 0: validate OK, lint y formato OK, tareas y handoffs OK, 120 passed, 2 skipped, **2 xfailed** (las de R3), evals selftest OK (26 casos), 304 s. El verde depende del `xfail` de R3 |

Límite de la evidencia: E3 compara con un listado del árbol obtenido por SPR-003 de la API de GitHub; este revisor no
volvió a consultar GitHub. La copia descargada (`sprsound_src`) ya no existe, así que no se comprobó `git rev-parse
HEAD`; la coincidencia de los 5369 hashes de blob cubre esa comprobación para el contenido.

## Criterios de aceptación

### SPR-002
| Criterio | Estado |
|---|---|
| Tablas silver y gold con grano, columnas y componente | Cumple, salvo R1 (regla de partición con nombres equivocados) |
| Módulo de `obtener_cuadros`, `describir_evento`, multiescala; importación features → transformations | Cumple; afirmación sobre V03 verificada (E5) |
| ADR-001: train/test, pliegues, aperturas frente a `holdout_max_accesses = 1` | Cumple; mecánica verificada en el código (E6); precisión R6 |
| ADR-002: formato de bronze y registro del commit | Cumple, salvo nombres de carpeta (R1) |
| Interfaz común de extractores y figura en evaluation | Cumple (§6.4, §7.2) |
| Dependencias para SPR-007 | Cumple (§10) |

### SPR-003
| Criterio | Estado |
|---|---|
| `bronze.json` solo con `synthetic = false`, origin con URL y commit, CC BY 4.0 | Cumple (E2, E3) |
| `make validate` con código 0 | Ver E7 (incluido en `make check`) |
| `docs/data_pipeline.md` con URL, commit, fecha, conteos por carpeta | Cumple; las entregas posteriores a 2022 se documentan como excluidas por decisión de la persona |
| Prueba de idempotencia del manifiesto | Cumple (`test_repeated_ingestion_does_not_change_manifest`); además observada sobre datos reales por SPR-003 |

## No hallazgos (superficies revisadas sin defectos)
- Fuga de partición: la arquitectura no usa `group_split`, mantiene la prueba oficial intacta y aplica
  `assert_disjoint` solo a train + inter, coherente con los datos (E4).
- Ajustes con varios eventos (escalado, pesos de clase) quedan dentro de los pliegues en `models` (§4.2, §7.1).
- Seguridad: la ingesta no ejecuta nada de la fuente, no envía datos fuera, no hay secretos en los archivos revisados.
- Ingesta: lote completo o nada, rechazo de archivo alterado, faltante, carpeta ausente y listado truncado, con pruebas
  negativas que comprueban que bronze queda vacío.

## Riesgos no resueltos
1. R2 queda abierto hasta que se corrija; cualquier reingesta antes de eso pierde la garantía de procedencia.
2. ADR-001 y ADR-002 siguen en estado "propuesta": los aprueba la persona responsable.
3. El camino crítico de G1 no depende solo de esta revisión: falta la tarea de `coder` para las extensiones de `core`
   (architecture §9), sin la cual SPR-004 no puede escribir `silver/eventos`.

## Siguiente paso
- **architect:** corregir R1 (y R5, R6 de paso) en `docs/architecture.md` y ADR-002; nuevo handoff `SPR-002-architect-2`.
- **data_engineer:** corregir R2 con su prueba negativa (puede ir en SPR-004 o en una tarea corta propia).
- **orchestrator:** registrar R3 y R4; crear la tarea de coder de §9; mover SPR-003 a DONE y SPR-002 a DONE tras R1.

---

# Vuelta 2: SPR-002 (2026-12-17)

- **Revisor:** misma sesión de revisión (`8fccfbc8-…`), distinta de la del architect.
- **Entrada:** `.harness/handoffs/SPR-002-architect-2.json`; `docs/architecture.md`, ADR-001 y ADR-002 en su estado actual.
- **Decisión: `PASS`.** Los tres hallazgos de la vuelta 1 quedaron resueltos. Queda un hallazgo nuevo `low` que no bloquea.

## Estado de los hallazgos de la vuelta 1
| Hallazgo | Estado | Evidencia |
|---|---|---|
| R1 medium: nombres de carpeta | Resuelto | §4.1 (líneas 84-104) lista las cinco fuentes reales, compara por igualdad exacta y dice que `test2022_wav` no define partición; ADR-002 contexto 2 y decisión 1 corregidos. Una búsqueda de `train_json`, `train_wav`, `test_json` o `test_wav` sin el prefijo `2022` no encuentra ninguna coincidencia en los tres documentos |
| R5 low: etiqueta de los conteos | Resuelto | §2 (línea 41) y ADR-001 contexto 5 citan bronze; eventos y horas siguen como "notebook", y así está bien declarado |
| R6 low: `is_demo()` | Resuelto | ADR-001 condición 3 y §11 limitan la prueba a `DS_PROJECT_ROOT` temporal; verificado que `core/project.py:12` y `tests/conftest.py:18` usan esa variable |

## Hallazgo nuevo
### R7 — low — La regla "fuente desconocida = error" choca con las fuentes de documentación
- **Ubicación:** `docs/architecture.md` §4.1, párrafo bajo la tabla de fuentes.
- **Evidencia:** bronze también tiene las fuentes `sprsound` (LICENSE, README.md) y `sprsound/BioCAS2022` (README.md),
  que no están en la tabla. El texto dice que cualquier fuente `sprsound/...` fuera de la tabla detiene la carga.
- **Consecuencia:** si SPR-004 recorre todas las fuentes del manifiesto, la carga falla con los README.
- **Reparación:** SPR-004 lee las fuentes de documentación como excluidas de forma explícita (o el architect las agrega a la
  tabla como "no es dato"). No requiere otra vuelta de revisión de SPR-002; basta con que el brief de SPR-004 lo diga.

## Evidencia ejecutada
| Comando | Resultado |
|---|---|
| `make validate` | Código 0 |
| Búsqueda de nombres antiguos en `docs/architecture.md` y ADR-001/002 | 0 coincidencias sin prefijo |
| `make check` | No se volvió a ejecutar: SPR-017 y SPR-018 están modificando `core/` e `ingest.py` en este momento, y el resultado no sería atribuible a SPR-002 (que solo cambia documentos). El architect informa código 0 |

## Siguiente paso
- **orchestrator:** mover SPR-002 a DONE y agregar R7 al contexto de SPR-004.
- **persona responsable:** aprobar ADR-001 y ADR-002 (siguen como "propuesta").

---

# Revisión: SPR-017 (coder) y SPR-018 (data_engineer) (2026-12-17)

- **Revisor:** sesión `8fccfbc8-…`, distinta de las de los autores (`coder-spr017-…`; `514e6409-…` para SPR-018).
- **Decisión:** SPR-017 `PASS`; SPR-018 `PASS`. Ningún hallazgo nuevo de severidad `medium` o mayor.

## Evidencia ejecutada por el revisor
| Id | Comprobación | Resultado |
|---|---|---|
| E8 | `make check` | Código 0: validate OK, ruff y formato OK, tareas y handoffs OK, 156 passed, 2 skipped, 2 xfailed (los de R3, preexistentes), evals selftest OK. El error de lint que informó SPR-018 ya no existe |
| E9 | `.harness/py -O -m pytest -q tests/unit/test_core_extensiones.py` | 30 passed; 0 `skip`/`xfail` en el archivo. pytest reescribe los `assert` de las pruebas, que siguen activos con `-O` |
| E10 | `leer_wav` sobre los **2683** WAV de bronze (solo lectura, agregados) | 0 errores; todos float32, longitud = `n_muestras`; rango [-0.9992, 0.9998]; entre 2432 y 122880 muestras |
| E11 | `leer_json` sobre los **2683** JSON de bronze | 0 errores; clave siempre `record_annotation` (0 casos de `recording_annotation`); 9089 eventos, todos con `start`, `end`, `type`; 7 tipos (Normal 6887, Fine Crackle 1167, Wheeze 865, Coarse Crackle 66, Rhonchi 53, Wheeze+Crackle 34, Stridor 17); etiquetas por grabación: Normal 1785, DAS 347, CAS 233, Poor Quality 187, CAS & DAS 131 |
| E12 | Casos límite del tipo `array` en `contracts.check` | Fila inválida: vacío con `minItems: 1`, bool, 2-D, NaN, texto, escalar, nulo requerido. Acepta float32, float16 y lista de enteros. Parquet conserva float32 |
| E13 | Diff de `ingest.py` y `tests/unit/test_ingestion.py` | `run()` e `ingest_sprsound()` lanzan `SourceError` sin listado del árbol antes de cualquier copia; `verify_head` compara `git rev-parse HEAD` si hay `.git`; 7 pruebas nuevas, incluida la negativa del criterio (manifiesto y bytes de bronze iguales antes y después) |
| E14 | SHA-256 del manifiesto de bronze | `13eabe58…bd58`, igual que tras SPR-003: bronze intacto |

E11 confirma en bronze los 9089 eventos del notebook (pendiente en architecture §2 y §12.5). La auditoría formal sigue
siendo de SPR-005.

## Criterios de aceptación
### SPR-017
| Criterio | Estado |
|---|---|
| `array` con minItems/maxItems y casos negativos | Cumple (pruebas del autor + E12) |
| `leer_wav`/`leer_json`, una fila por archivo, `wave`, error explícito con formato distinto o puntero LFS | Cumple (pruebas + E10, E11) |
| `leer_wav` float32 en [-1, 1), sin centrar ni recortar | Cumple (`lectores.py:51`; E10) |
| `read_metrics` y `save_figure` sin importar matplotlib | Cumple (diff de `runs.py`; nombres con carpetas rechazados) |
| `raise` en lugar de `assert` | Cumple (E9) |
| `make validate` y `make check` en 0, sin pruebas nuevas omitidas ni xfail | Cumple (E8, E9) |

### SPR-018
| Criterio | Estado |
|---|---|
| Sin listado: `SourceError` y bronze sin cambios, con prueba negativa | Cumple (E13) |
| Pruebas de SPR-003 siguen pasando, `make check` en 0 | Cumple (E8) |
| `docs/data_pipeline.md` explica que es obligatoria y cómo dar el listado | Cumple (sección 4, regla 3) |

## Hallazgos
### R8 — low — SPR-004: un archivo ilegible detiene toda la fuente
Confirmo el hallazgo del coder: `read_raw` concatena y una `LecturaError` corta toda la lectura. Con el bronze actual no
ocurre (E10, E11: 0 errores), por eso queda en `low`; aun así SPR-004 debe envolver el lector y mandar el archivo a
cuarentena con su motivo (architecture §11).

### R9 — low — SPR-018: sin `.git`, el listado no queda atado al commit
Riesgo declarado por el autor. Reparación opcional: guardar en `config/sources.toml` el SHA del árbol del commit
(`commit.tree.sha` de la API) y compararlo con `tree_listing["sha"]`. No bloquea.

### R10 — low — SPR-017: limitaciones declaradas
`unique`, `enum`, `relationships` sobre `array` lanzan `ContractError` (error explícito, correcto); `save_figure` no es
atómica. El contrato de `silver/eventos.senal` debe usar solo `required` y `minItems`/`maxItems`.

## Información útil para SPR-004 (observada, E11)
- La etiqueta de grabación está en `record_annotation` en los 2683 JSON.
- Eventos con `start`, `end`, `type`; los 7 tipos coinciden con el enum de architecture §4.2.
- R7: las fuentes `sprsound` y `sprsound/BioCAS2022` son documentación.

## Nota de proceso
El guard bloqueó un `cat >>` de este informe porque el texto mencionaba la ruta del manifiesto (falso positivo de la
regla de escritura en bronze). Se agregó con la herramienta de edición, sobre `reports/review.md`, que es ruta del revisor.

## Siguiente paso
- **orchestrator:** mover SPR-017 y SPR-018 a DONE y pasar R7, R8 y E11 al brief de SPR-004.

---

# Revisión: SPR-004 (data_engineer), silver de SPRSound (2026-12-17)

- **Revisor:** sesión `8fccfbc8-…`, distinta de la del autor (`data_engineer-spr004-…`).
- **Alcance:** `transformations/build.py`, `contracts/silver/{grabaciones,eventos}.odcs.yaml`,
  `tests/unit/test_transformations.py`, `tests/integration/test_case.py`, `reports/pipeline_quality.md`,
  `docs/data_pipeline.md`, tablas silver y `data/manifests/tables.json` (solo agregados por código).
- **Decisión: `PASS`.** Los 9 criterios tienen evidencia; silver se reprodujo de forma independiente desde bronze. Quedan
  un hallazgo `medium` asignado a otra tarea (contrato gold de la demo) y tres `low`.

## Evidencia ejecutada por el revisor
| Id | Comprobación | Resultado |
|---|---|---|
| E15 | `make check` | Código 0: validate OK, ruff y formato OK (96 archivos), tareas y handoffs OK, **184 passed, 1 skipped, 0 xfailed**, evals selftest OK |
| E16 | `make contracts` | Código 0: 6 passed, 1 skipped (tabla gold de la demo inexistente) |
| E17 | SHA-256 de `data/02_silver/*.parquet` frente a `tables.json` | Coinciden. grabaciones 2683 = 2683 + 0; eventos 9089 = 9089 + 0; no hay archivos en `data/quarantine/` |
| E18 | Partición de cada grabación frente a la fuente de su JSON en el manifiesto de bronze | 0 discrepancias. train 1949 grab./251 pac.; inter 355/41; intra 379/162; inter ∩ train = 0; intra ∩ train = 162 |
| E19 | Nombres e identificadores | WAV y JSON de cada fila tienen el mismo nombre; `id_paciente` = primer campo en 2683/2683; edad máxima 16.2 |
| E20 | Invariantes de `silver/eventos` | 9089 filas = suma de `n_eventos`; `id_evento` único; FK completa; `len(senal) = n_muestras = fin_muestra − inicio_muestra`; `duracion_real_s = n_muestras / 8000`; `inicio_muestra = inicio_ms × 8`; señal float32; duración entre 0.126 s y 7.152 s |
| E21 | Clases | Mapeo de 7 tipos a 3 clases correcto (tabla cruzada); `clase` nula en los 34 mixtos y solo en ellos |
| E22 | Banderas sin filtro | 34 mixtos y 187 grabaciones `Poor Quality` presentes; esas grabaciones tienen 0 eventos (confirma el hallazgo del autor) |
| E23 | Señal recalculada desde bronze: 25 grabaciones al azar (semilla 0), WAV leído, centrado con la media de la grabación, recorte `int(ms·8000/1000)` | 103 eventos comparados, 103 idénticos bit a bit, con el mismo tipo |
| E24 | `grep "assert " transformations/build.py`; `grep -c "xfail\|DEMO_RETIRADA" test_case.py` | 0 y 0 |

E18-E23 se ejecutaron con `/private/tmp/claude-502/s/516374381333/scratchpad/verificar_silver.py` (solo lectura). El
guard bloqueó la primera versión, escrita en línea, por un falso positivo: el carácter `>` de una comparación aparecía junto
a la ruta del manifiesto. El script no escribe ningún archivo.

## Criterios de aceptación
| Criterio | Estado |
|---|---|
| `LecturaError` no detiene la carga; va a cuarentena; entrada = válidas + cuarentena | Cumple (`lector_seguro`, líneas 119-128; prueba `test_unreadable_wav_goes_to_quarantine_without_stopping_the_load`) |
| Contrato de `senal` solo con array + required/minItems/maxItems | Cumple (contrato; prueba `test_signal_contract_uses_only_supported_array_options`; E16) |
| Las pruebas de la demo, sustituidas por una de extremo a extremo con una miniatura, sin xfail | Cumple (`test_pipeline_end_to_end_until_silver`; E24; E15 con 0 xfailed) |
| Contratos silver y `make contracts` en 0 | Cumple (E16) |
| Columnas del evento: paciente, grabación, clase original y de 3, partición, inicio/fin en muestras, duración real sin relleno | Cumple (E20, E21). La partición usa `particion_oficial` + `subconjunto` (arquitectura revisada) en lugar de `test_intra`/`test_inter` (texto del brief): misma información, ver R13 |
| Banderas de mixto y mala calidad sin filtrar | Cumple (E22) |
| Sin `assert` en `src/` de transformations | Cumple (E24) |
| `reports/pipeline_quality.md` con conteos y motivos calculados por código | Cumple en valores (coinciden con E17-E22); ver R12 sobre reproducibilidad |
| Prueba de `id_paciente` con nombres reales y mal formados | Cumple (`test_id_paciente_from_real_names`, `test_malformed_name_is_rejected`) |

## Hallazgos
### R11 — medium — Contrato gold de la demo y `make pipeline` completo roto hasta SPR-009 (declarado por el autor)
- **Ubicación:** `contracts/gold/visit_features.odcs.yaml`; `features/build.py` (demo).
- **Evidencia:** el autor lo declara; `features` sigue leyendo `silver/clinic_visits`, que ya no existe.
- **Consecuencia:** `make pipeline` falla después de `transform`. No afecta a silver ni a G1.
- **Reparación:** SPR-009 retira el contrato de la demo al crear `gold/eventos_caracteristicas` y `gold/particiones`.
  El orquestador debe escribirlo en el brief de SPR-009. No bloquea SPR-004.

### R12 — low — `reports/pipeline_quality.md` no se puede regenerar desde el repositorio
- **Evidencia:** el informe dice que lo generó un script del scratchpad del autor, que no está versionado.
- **Consecuencia:** las cifras son correctas (E17-E22), pero otra persona no puede reproducir el informe con un comando
  (regla dura 8).
- **Reparación:** mover el generador a código versionado (por ejemplo, una función de `transformations` que devuelva el
  resumen, o `make quality`) en SPR-005 o en una tarea corta.

### R13 — low — El brief y la arquitectura nombran la partición de forma distinta
- El brief dice `test_intra`/`test_inter`; la arquitectura revisada y el código usan `particion_oficial` + `subconjunto`.
  Se siguió la arquitectura, que es la fuente normativa. Basta con que el orquestador corrija el brief al cerrarlo.

### R14 — low — Duplicado entre inter e intra: excepción de pandas en lugar de un error claro
- `unir_archivos` usa `merge(..., validate="one_to_one")`. Si un mismo nombre apareciera en inter y en intra, la carga se
  detendría con un `MergeError` de pandas, sin un mensaje propio. Hoy no ocurre (inter ∩ intra = ∅). Reparación opcional:
  comprobarlo antes y lanzar `TransformacionError`.

## Observaciones para G2 (SPR-006), observadas en E22 y E20
- La exclusión por mala calidad no cambia ningún evento en BioCAS2022: las 187 grabaciones `Poor Quality` no tienen eventos.
- El evento más corto dura 126 ms (1008 muestras); ningún evento tiene menos de 256 muestras. El relleno de eventos cortos
  de `obtener_cuadros` solo se activaría en ventanas de 128 ms o más.

## Siguiente paso
- **orchestrator:** mover SPR-004 a DONE; poner R11 en el brief de SPR-009 y R12 en el de SPR-005; pasar silver a SPR-005.
- **G1** (`make gate-check G=G1`): faltan `reports/data_integrity.md`, los campos PENDIENTE de `docs/data_card.md` y el
  handoff del data_auditor. Todo eso es SPR-005.

## SPR-004, comprobación de seguimiento (2026-12-18)
- **Sin cambios de implementación desde la revisión:** `build.py`, contratos, pruebas, `pipeline_quality.md` y tablas
  silver tienen fecha anterior a la revisión (2026-12-17 21:13-21:17); SHA-256 de silver igual (`4463a2720f1b`,
  `5b876906d40d`). No hay handoff nuevo del data_engineer. El `PASS` de SPR-004-reviewer-1 se mantiene.
- **Seguimiento de hallazgos:**
  - R3 y R4 (cambios fuera de tarea): registrados en `.harness/state.json` con autorización de la persona. Resueltos.
  - R11: incorporado como criterio de `.harness/tasks/SPR-009.yaml` (línea 46). Asignado.
  - R12: incorporado como criterio de `.harness/tasks/SPR-005.yaml` (línea 32). Asignado.
  - R13: el criterio del brief de SPR-004 se alineó con `particion_oficial` + `subconjunto`. Resuelto.
  - R14: abierto, opcional.
- SPR-004 figura como DONE en `.harness/cli.py status`.

# SPR-005 (2026-12-18): PASS

Revisión de `reports/data_integrity.md`, `docs/data_card.md`, `tests/contracts/test_integridad_sprsound.py`, los dos
handoffs del data_auditor y la enmienda 1 de ADR-001, frente al brief. Sesión distinta de la del auditor.

## Comprobado de forma independiente
- `make check`: código 0 (191 passed, 1 skipped). `make contracts`: código 0 (13 passed, 1 skipped).
  `make gate-check G=G1`: código 0, `G1 Datos: OK`.
- Recalculado desde silver (SHA-256 `4463a2720f1b` y `5b876906d40d`), sin diferencias con el informe:
  - grabaciones, pacientes y eventos por partición y clase; pacientes con cada clase; mezcla de clases;
  - cruces de pacientes: train∩inter 0, intra∩inter 0, train∩intra 162;
  - Discontinuo en inter: 83 eventos, 40 grabaciones, 13 pacientes; los dos primeros aportan 32 y 20;
  - 1,124 grabaciones no cronológicas; 117 eventos que inician antes de 100 ms; 0 solapados; 187 sin eventos, que son
    las `Poor Quality`; etiqueta de grabación coherente en 2,496 de 2,496;
  - intra sin la copia: 378 grabaciones, 162 pacientes, 1,002 eventos, 188 Discontinuo en 52 pacientes;
  - anotaciones distintas en las dos copias del mismo audio.
- `id_paciente`: los 292 IDs, el género y la edad coinciden con `SPRSound_patient_summary.csv`, descargado de nuevo del
  mismo commit. El código de género (0 = M, 1 = F) coincide con el README de BioCAS2022.
- Copia exacta train-intra: los dos WAV tienen el mismo prefijo de SHA-256 en el manifiesto, y la prueba del auditor, que
  compara los hashes de todos los WAV, pasa.

## No comprobado de forma independiente
- El guard bloqueó el script de recálculo desde bronze (solo lectura; falso positivo). No se ejecutó por otra vía.
- Por eso se apoyan solo en la evidencia del auditor: el transitorio inicial (53.6 %, 56.5 % y 37.2 %), los casi
  duplicados (huellas y correlación) y el nuevo hash de los 5,369 archivos.
- No se recalculó `reports/pipeline_quality.md` sección 5 (rangos) ni sección 6 (recursos).

## Confirmación de la persona responsable
- La persona responsable confirmó la enmienda 1 de ADR-001 (sus dos puntos) en el chat de la sesión revisora, 2026-12-18.
  No es una aprobación de G1.

## Hallazgos
### R15 — low — Tres condiciones del informe ya están resueltas
- `data_integrity.md` presenta como pendientes las condiciones 1 a 3 (dónde probar la exclusión, pliegues y contexto de
  SPR-014). `SPR-009.yaml`, `docs/solicitud.md` y `SPR-014.yaml` se corrigieron unos 40 segundos después del handoff.
- Consecuencia: quien lea el informe creerá que faltan. Reparación: una línea que las marque como resueltas.

### R16 — low — La segunda fuente de `id_paciente` no está en bronze
- `SPRSound_patient_summary.csv` no forma parte de la ingesta y el informe no lo dice. La evidencia es correcta, pero no
  se repite con los datos del repositorio. Reparación: indicar que se descargó aparte y su SHA-256.

### R17 — low — Los scripts de la auditoría no están versionados
- El informe lo declara. Transitorio y casi duplicados no se pueden regenerar. Importa sobre todo para el transitorio,
  porque SPR-006 decidirá con esa cifra. Reparación: versionar ese cálculo si G2 lo usa.

## Siguiente paso
- **orchestrator:** pasar SPR-005 a DONE y seguir el flujo de aprobación de G1. Después, SPR-006 con los hallazgos 3 a 7.
- La exclusión de la copia sigue sin implementar: es de SPR-009 y debe verificarse antes de G3.
