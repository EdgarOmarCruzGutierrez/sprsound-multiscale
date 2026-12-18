# Arquitectura

Responsable: Architect (SPR-002). Describe la arquitectura acordada para SPRSound. Las decisiones difíciles de revertir y sus
alternativas están en `docs/decisions/` (ADR-001 particiones y conjunto final; ADR-002 formato de bronze).

Convención de certeza: **observado** = leído en el código, calculado sobre bronze o leído en las salidas guardadas del
notebook de antecedentes (se dice cuál);
**inferido** = deducido de lo observado; **propuesto** = decisión de este documento, aún sin implementar.

## 1. Resumen de decisiones

1. Bronze guarda cada WAV y JSON de SPRSound por separado, en la fuente `sprsound/<carpeta oficial>`, con el commit en
   `origin` (ADR-002).
2. Silver tiene dos tablas: `grabaciones` (grano grabación) y `eventos` (grano evento, con la señal del evento).
3. Gold tiene dos tablas: `particiones` (grano paciente del train oficial, pliegues de CV anidada, sin columna `split`) y
   `eventos_caracteristicas` (grano evento, **todas** las variantes de características en una sola tabla, con `split`).
4. `split = "test"` para toda la prueba oficial (intra e inter); `split = "train"` para el train oficial. No existe
   `split = "validation"`: la validación son los pliegues guardados en `particiones` (ADR-001).
5. Una sola tabla gold con filas `test` ⇒ una sola llamada a `open_holdout` ⇒ un acceso, igual a `holdout_max_accesses = 1`.
6. `obtener_cuadros` vive en `transformations/cuadros.py`, módulo puro (sin `LayerIO` ni lectura de archivos).
   `features` lo importa. `describir_evento` y las características multiescala viven en `features/extractores.py`.
7. Antes de SPR-004 hace falta una extensión pequeña de `core/` (sección 9): tipo `array` en contratos, lectores de WAV y
   JSON y lectura de métricas.

## 2. Requisitos

### Funcionales
| Uso | Componente |
|---|---|
| Copiar SPRSound sin cambios y registrar su commit | `ingestion` → bronze |
| Leer WAV y JSON, segmentar eventos, calcular la duración real antes de rellenar | `transformations` → silver |
| Calcular las 62 variables (original y con el último cuadro anclado) y las variantes multiescala por evento | `features` → gold |
| Asignar `split` desde la partición oficial y guardar pliegues de CV anidada por paciente | `features` → gold |
| CV anidada por paciente para cada variante y modelo; ajuste final con todo el train oficial | `models` |
| Métricas con IC por bootstrap agrupado por paciente, comparaciones pareadas, figura principal | `evaluation` → `reports/` |
| Presentación de los Experimentos 1 y 2 | `notebooks/COMIA_01_Baseline.ipynb`, `notebooks/COMIA_02_Multiscale.ipynb` |

### No funcionales
| Requisito | Valor | Estado |
|---|---|---|
| Grabaciones y pacientes | 2,683 grabaciones (train 1,949; prueba 734 = inter 355 + intra 379). Pacientes: train 251, inter 41, intra 162; los 162 de intra están todos en train; inter no comparte pacientes con train ni con intra; 251 + 41 = 292 distintos | Observado en bronze (commit `bca1e514…`): grabaciones en `docs/data_pipeline.md` sección 3 (SPR-003); pacientes recalculados por el revisor (handoff SPR-002-reviewer-1) |
| Eventos y audio | 9,089 eventos; 8.16 h de audio a 8 kHz, 16 bits, mono; bronze ocupa 0.439 GiB | Eventos y horas: observados en las salidas del notebook de antecedentes, aún no recalculados en bronze (SPR-004/SPR-005). Tamaño de bronze: observado en `docs/data_pipeline.md` |
| Tamaño en memoria de la señal de los eventos | Del orden de 0.5 GB en float32 (≈ 235 millones de muestras en total; los eventos cubren cerca de la mitad de cada grabación) | Inferido, sin medir. SPR-004 lo mide |
| Tamaño de gold | ≈ 9,089 filas × ≈ 250 columnas numéricas | Inferido; cabe en memoria |
| Frecuencia de actualización | Una ingesta por commit fijado; no hay datos nuevos | Supuesto del plan |
| Uso del resultado | Reporte (`consumption = report`) | `project.toml` |
| Motor | pandas + parquet en un solo equipo (`scale = memory`) | `project.toml`; no hay medición que justifique otro |
| Tiempo de cómputo de la CV anidada | No medido. El notebook de antecedentes reporta "alrededor de una hora" para todo el notebook | No se afirma ninguna velocidad |

## 3. Flujo de datos

```mermaid
flowchart LR
    F[SPRSound<br/>commit fijado] -->|ingestion<br/>LayerIO.ingest por archivo| B[(bronze<br/>sprsound/carpeta oficial<br/>SHA-256 + commit en origin)]
    B -->|transformations<br/>read_raw + core.lectores| SG[(silver/grabaciones)]
    B -->|transformations| SE[(silver/eventos<br/>con señal del evento)]
    B -.->|filas inválidas| Q[(cuarentena)]
    SE -->|features/particiones| GP[(gold/particiones<br/>pliegues por paciente<br/>sin split)]
    SE -->|features/build + extractores<br/>importa transformations.cuadros| GE[(gold/eventos_caracteristicas<br/>split train)]
    GE -.->|split == test<br/>intra + inter| H[(gold/_holdout/<br/>eventos_caracteristicas)]
    GP --> M[models<br/>CV anidada + ajuste final]
    GE --> M
    M -->|artifacts/*.joblib| E[evaluation]
    M -->|predicciones fuera de pliegue| E
    H -->|make final: una apertura| E
    E --> R[reports/metrics/cv.json<br/>reports/metrics/final.json]
    R --> FIG[evaluation/figura.py<br/>reports/figures/]
    N[notebooks COMIA_01 y COMIA_02] -.->|solo importan funciones| M
    N -.-> E
```

Linaje: `data/manifests/bronze.json` (hash y commit por archivo), `data/manifests/tables.json` (hash, contrato y
entradas de cada tabla silver y gold, lo escribe `LayerIO.write`), y `run` en cada `reports/metrics/*.json`
(`core.runs.provenance`: commit, hash de datos, hash de protocolo, semilla).

## 4. Tablas silver y gold

Tipos según `core/contracts.py`. `array` todavía no existe (sección 9). Todas las tablas tienen contrato en
`contracts/<capa>/<tabla>.odcs.yaml` antes de escribirse.

### 4.1 `silver/grabaciones` (grano: una grabación)
Escribe: `transformations` (SPR-004). Lee estas cinco fuentes de bronze (nombres exactos, observados en
`docs/data_pipeline.md` sección 3):

| Fuente en bronze | Contenido | ¿Define la partición? |
|---|---|---|
| `sprsound/BioCAS2022/train2022_json` | JSON del train oficial | Sí: `train` |
| `sprsound/BioCAS2022/train2022_wav` | WAV del train oficial | No; se une al JSON por nombre |
| `sprsound/BioCAS2022/test2022_json/inter_test_json` | JSON de la prueba inter | Sí: `test` + `inter` |
| `sprsound/BioCAS2022/test2022_json/intra_test_json` | JSON de la prueba intra | Sí: `test` + `intra` |
| `sprsound/BioCAS2022/test2022_wav` | WAV de inter e intra juntos | **No**: la partición de cada WAV de prueba la define solo la subcarpeta de su JSON |

La regla compara la fuente completa por igualdad exacta (no por prefijo ni por comodín). Una fuente `sprsound/...`
que no esté en esta tabla detiene la carga con error: no se asigna partición por defecto.

| Columna | Tipo | Regla |
|---|---|---|
| `id_grabacion` | string, PK | Nombre del archivo sin extensión, p. ej. `40069321_15.3_0_p1_981` |
| `id_paciente` | string, requerido | Primer campo del nombre (`paciente_edad_género_punto_número`; formato por verificar en SPR-005) |
| `edad_anios` | number | Segundo campo |
| `genero` | string, enum `masculino`/`femenino` | Tercer campo: 0 = masculino, 1 = femenino (README, según el notebook) |
| `punto` | string, enum `p1`..`p4` | Cuarto campo |
| `particion_oficial` | string, enum `train`/`test` | Fuente del **JSON**: `sprsound/BioCAS2022/train2022_json` → train; `sprsound/BioCAS2022/test2022_json/inter_test_json` o `.../intra_test_json` → test. La fuente del WAV no se usa |
| `subconjunto` | string, enum `intra`/`inter`, nulo en train | Fuente del **JSON**: `sprsound/BioCAS2022/test2022_json/intra_test_json` → intra; `sprsound/BioCAS2022/test2022_json/inter_test_json` → inter |
| `etiqueta_grabacion` | string, enum `Normal`, `CAS`, `DAS`, `CAS & DAS`, `Poor Quality` | `record_annotation` (o `recording_annotation`) del JSON |
| `mala_calidad` | boolean | `etiqueta_grabacion == "Poor Quality"`. Se marca, no se filtra |
| `fs` | integer | Debe ser 8000; otro valor va a cuarentena |
| `n_muestras` | integer, ≥ 1 | Muestras del WAV |
| `duracion_s` | number | `n_muestras / fs` |
| `n_eventos` | integer, ≥ 0 | Longitud de `event_annotation` |
| `archivo_wav`, `archivo_json` | string | Clave de bronze (`_source_file`) de cada archivo |
| `commit_fuente` | string, patrón `[0-9a-f]{40}` | Del `origin` del manifiesto de bronze; todos los archivos deben tener el mismo commit o la carga se detiene |

Cuarentena (filas inválidas, con motivo): WAV sin JSON o al revés, nombre mal formado, WAV que no es mono de 16 bits a
8 kHz. Filas de entrada = válidas + cuarentena.

### 4.2 `silver/eventos` (grano: un evento anotado)
Escribe: `transformations` (SPR-004). Llave foránea `id_grabacion` → `grabaciones.id_grabacion` (se escribe primero
`grabaciones`).

| Columna | Tipo | Regla |
|---|---|---|
| `id_evento` | string, PK | `f"{id_grabacion}_e{indice:02d}"`, con `indice` = posición en `event_annotation` |
| `id_grabacion` | string, FK | |
| `id_paciente` | string, requerido | Copiado de la grabación |
| `particion_oficial`, `subconjunto` | string | Copiados de la grabación |
| `indice_evento` | integer, ≥ 0 | |
| `tipo_evento` | string, enum de 7 tipos | `Normal`, `Rhonchi`, `Wheeze`, `Stridor`, `Coarse Crackle`, `Fine Crackle`, `Wheeze+Crackle` |
| `clase` | string, enum `Normal`/`Continuo`/`Discontinuo`, nulo si `es_mixto` | Mapeo del notebook de antecedentes |
| `es_mixto` | boolean | `tipo_evento == "Wheeze+Crackle"`. Se marca, no se filtra |
| `grabacion_mala_calidad` | boolean | Copiado de `grabaciones.mala_calidad` |
| `inicio_ms`, `fin_ms` | integer | Del JSON |
| `inicio_muestra`, `fin_muestra` | integer | `int(ms * fs / 1000)`, igual que el notebook |
| `n_muestras` | integer, ≥ 1 | `len(senal)` |
| `duracion_real_s` | number, > 0 | `n_muestras / fs`, **sin relleno** (corrige el Experimento 1, paso 4) |
| `senal` | array de float32 | Muestras del evento en [-1, 1), centradas con la media de **su grabación**, como `leer_wav(centrar=True)` del notebook |

Cuarentena: `fin_ms <= inicio_ms`, evento fuera de la grabación, segmento vacío, tipo desconocido.

Reglas que separan silver de las decisiones científicas:
- Las exclusiones (evento mixto, grabación de mala calidad) **no** son invalidez: las filas quedan en silver con su
  bandera. La exclusión la aplica `features` según G2 (SPR-006).
- El centrado por grabación es una operación por registro, sin ajuste con otros registros: no hay fuga. Cualquier
  escalado o normalización **ajustado con varios eventos** está prohibido en `transformations` y en `features`; vive en
  los pipelines de `models`, dentro de cada pliegue.

### 4.3 `gold/particiones` (grano: un paciente del train oficial)
Escribe: `features/particiones.py` (SPR-009). Lee: `silver/eventos` con `particion_oficial == "train"`.

| Columna | Tipo | Regla |
|---|---|---|
| `id_paciente` | string, PK | Solo pacientes con eventos del train oficial |
| `pliegue_externo` | integer, 0..K_ext-1 | Pliegue de la CV externa |
| `pliegue_interno_e0` … `pliegue_interno_e{K_ext-1}` | integer, -1..K_int-1 | Pliegue interno dentro del train externo `e`; -1 si el paciente está en el pliegue externo `e` |

No tiene columna `split`, así que `LayerIO.write` no genera `_holdout` para ella. Detalle y razones en ADR-001.

### 4.4 `gold/eventos_caracteristicas` (grano: un evento)
Escribe: `features/build.py` (SPR-009 crea la tabla con las variables base; SPR-010 la reconstruye con las columnas
multiescala). Lee: `silver/eventos`.

| Columna | Tipo | Regla |
|---|---|---|
| `id_evento` | string, PK | |
| `id_grabacion`, `id_paciente` | string, requerido | |
| `tipo_evento`, `clase` | string | `clase` nula solo en eventos mixtos |
| `particion_oficial` | string, enum `train`/`test` | |
| `subconjunto` | string, enum `intra`/`inter`, nulo en train | |
| `split` | string, enum `train`/`test` | `test` ⇔ `particion_oficial == "test"` (ADR-001) |
| `incluido` | boolean | Resultado de las reglas de exclusión congeladas en G2 |
| `motivo_exclusion` | string, nulo si `incluido` | `evento_mixto`, `mala_calidad`, ... |
| `duracion_real_s` | number | Copia de silver, para auditoría |
| `<extractor>__<variable>` | number, requerido | Una columna por variable de cada extractor (sección 6). Nunca NaN |

Por qué una sola tabla para todas las variantes: cada tabla gold con filas `test` crea su propio archivo en `_holdout/`,
y cada `open_holdout(tabla)` cuenta un acceso (observado en `core/layers.py` y `core/holdout.py`). Una tabla por
variante obligaría a abrir el conjunto final hasta siete veces. Detalle en ADR-001.

Comprobación de fuga en `features`: `core.splits.assert_disjoint` se aplica a las filas de train y de prueba **inter**.
No se aplica a intra: los 162 pacientes de intra también están en el train oficial (observado en bronze por el
revisor, handoff SPR-002-reviewer-1; SPR-005 lo documenta en la auditoría). Esa coincidencia es propia de la fuente y la trata SPR-006.

## 5. Particiones y conjunto final
Resumen de ADR-001:
1. `split` sale de la carpeta oficial; `core.splits.group_split` **no** se usa en este proyecto.
2. El train oficial se divide solo en pliegues de CV anidada por `id_paciente`, guardados en `gold/particiones`.
   K_ext = 5 y K_int = 3 vienen de los antecedentes; SPR-006 los ratifica o los cambia antes de crear la tabla.
3. `gold/particiones` se crea una vez. Si ya existe, `features/particiones.py` la recalcula y **falla** si el resultado
   difiere; no la sobrescribe. Su SHA-256 (en `data/manifests/tables.json`) se copia en cada archivo de métricas como
   `particiones_sha256`: así se comprueba que todas las variantes usaron las mismas particiones.
4. Toda la prueba oficial queda en `gold/_holdout/eventos_caracteristicas.parquet`. `evaluation.run_final` la abre
   **una vez**, evalúa todas las variantes congeladas en G2 sobre intra e inter y escribe `reports/metrics/final.json`
   en una sola llamada a `write_metrics`.

## 6. Cuadros, extractores y variantes

### 6.1 Ubicación por capas
| Función | Módulo | Componente | Por qué |
|---|---|---|---|
| `obtener_cuadros(seg, ventana_ms, fs=8000, *, anclar_final=True)` | `transformations/cuadros.py` | transformations | Lo pide el plan (segmentación y cuadros en transformations) y lo implementa SPR-008 |
| `variables_espectrales(W, fs)` (30 por cuadro) | `features/extractores.py` | features | Cálculo de características |
| `describir_evento(seg, fs=8000, *, anclar_final=True)` (62 por evento) | `features/extractores.py` | features | Ídem |
| `variables_temporales(W)` (7 por cuadro) y `caracteristicas_multiescala(seg, ventana_ms, fs=8000)` | `features/extractores.py` | features | Ídem |
| `asignar_pliegues(eventos_train, k_ext, k_int, semilla)` | `features/particiones.py` | features | La partición se decide en features (AGENTS.md B.4) |

### 6.2 `features` puede importar de `transformations`, con una condición
- `validate.py` **no** revisa importaciones entre componentes: V03 solo prohíbe importar `notebooks` y `tests`; V04 y
  V05 revisan llamadas a `LayerIO` y lecturas directas dentro de cada archivo (observado en `.harness/validate.py`,
  `v03_v05_code` y `_layers`). Importar `obtener_cuadros` desde `features` no viola ninguna regla de capas.
- Riesgo que sí existe: `LayerIO(__name__)` toma los permisos del módulo **donde se escribe**. Si `features` llamara a
  una función de `transformations` que crea un `LayerIO`, obtendría permisos de lectura de bronze.
- Regla (propuesta, la comprueba una prueba de SPR-012):
  1. `transformations/cuadros.py` es puro: solo numpy, sin `LayerIO`, sin lectura ni escritura de archivos.
  2. Desde `features` solo se importa `transformations.cuadros`. Cualquier otra importación de `transformations` es un
     error.
  3. La prueba recorre el AST de `src/sprsound_multiscale/features/` y de `transformations/cuadros.py` y falla si se
     rompe 1 o 2.

### 6.3 Contrato de `obtener_cuadros`
- Entrada: `seg` arreglo 1-D finito; `ventana_ms` con `n = ventana_ms * fs / 1000` entero y ≥ 2; `fs` entero > 0.
- Salida: arreglo `(n_cuadros, n)` float64. Paso `n // 2`. Si `len(seg) < n`, se rellena con ceros hasta `n` y sale un
  cuadro. Con `anclar_final=True`, si el último inicio regular no es `len(seg) - n`, se agrega un cuadro que termina en
  la última muestra. Con `anclar_final=False` reproduce el notebook de antecedentes.
- Errores: `ValueError` explícito si `seg` está vacío, no es 1-D, tiene NaN o infinitos, o `n` no es entero. Sin `assert`.
- Sin efectos secundarios; idempotente.

### 6.4 Interfaz común de extractores
Un extractor es una función pura registrada con nombre:

```python
# features/extractores.py
Extractor = Callable[[np.ndarray, int], dict[str, float]]  # (seg, fs) -> {variable: valor}, orden estable

EXTRACTORES: dict[str, Extractor] = {
    "base62o": partial(describir_evento, anclar_final=False),  # 62 variables, último cuadro original
    "base62": partial(describir_evento, anclar_final=True),  # 62 variables, último cuadro anclado
    "ms04": partial(caracteristicas_multiescala, ventana_ms=4),
    "ms08": partial(caracteristicas_multiescala, ventana_ms=8),
    "ms16": partial(caracteristicas_multiescala, ventana_ms=16),
    "ms32": partial(caracteristicas_multiescala, ventana_ms=32),
}

VARIANTES: dict[str, tuple[str, ...]] = {  # variante -> extractores cuyas columnas usa
    "base62o": ("base62o",),
    "base62": ("base62",),
    "ms04": ("ms04",),
    "ms08": ("ms08",),
    "ms16": ("ms16",),
    "ms32": ("ms32",),
    "multiescala": ("ms04", "ms08", "ms16", "ms32"),
}


def columnas(variante: str) -> list[str]: ...  # prefijos f"{extractor}__", en el orden de VARIANTES
```

Garantías:
1. Cada extractor devuelve siempre las mismas llaves en el mismo orden, con valores finitos; si no, lanza `ValueError`.
   La columna gold es `f"{extractor}__{variable}"`. La variable que el notebook tomaba con `F[:, -2]` se llama
   `curtosis_max` y se obtiene por nombre.
2. La concatenación no es un extractor nuevo: la variante `multiescala` es la unión de las columnas de las cuatro escalas
   cortas. Por eso sus valores son idénticos a los de cada escala sola.
3. Todas las variantes salen de la misma tabla gold y se entrenan con la misma `gold/particiones`. `models` recibe la
   variante por nombre y selecciona columnas con `columnas(variante)`; no recibe otra tabla ni otros pliegues.
4. Agregar una variante (por ejemplo, la rama wavelet de SPR-011) es agregar un extractor y una entrada en `VARIANTES`.
   `gold/particiones` no cambia.
5. La lista de variantes que llegan a la prueba oficial la congela G2. `run_final` toma esa lista de la configuración
   y falla si falta algún modelo final de la lista.

Pendiente de G2 (no lo decide este documento): cómo se resumen por evento las 7 variables por cuadro (por ejemplo,
media, desviación y máximo), la regla para curtosis y factor de cresta en cuadros de varianza 0, qué se calcula a 64
y 128 ms, y cuál base (original o anclada) es la línea base principal. Los extractores reciben estas reglas como
parámetros leídos de `config/experiments/*.toml` con `core.project.load`.

## 7. Modelos y evaluación

### 7.1 `models` (lee gold; escribe solo `artifacts/` con `core.runs.save_model`)
- `models/cv.py`: `cv_anidada(tabla, particiones, variante, modelo, espacio, *, semilla) -> pd.DataFrame` con
  predicciones fuera de pliegue: `id_evento`, `id_paciente`, `pliegue_externo`, `clase`, `pred`, `proba_<clase>` y los
  hiperparámetros elegidos en cada pliegue externo. Los pliegues internos llegan como `PredefinedSplit` construido con
  `pliegue_interno_e{k}`; no se recalculan.
- Todo lo que se ajusta (escalado, pesos de clase, búsqueda de hiperparámetros) vive dentro de un `Pipeline` que se
  ajusta en cada pliegue. Los pesos de XGBoost los calcula un envoltorio cuyo `fit` usa solo la `y` que recibe, es decir,
  las etiquetas del pliegue interno de entrenamiento (requisito de SPR-009).
- `models/train.py`: `ajustar_final(variante, modelo)` ajusta con todo el train oficial incluido y guarda
  `artifacts/final__<variante>__<modelo>.joblib`. La forma de elegir los hiperparámetros finales la fija G2.

### 7.2 `evaluation` (lee gold y `reports/metrics/`; escribe `reports/` con `core.runs`)
- `evaluation/evaluate.py`
  - `run()`: corre `cv_anidada` para todas las variantes y modelos de la configuración, arma una tabla ancha de
    predicciones (`id_evento`, `id_paciente`, `clase`, `pred__<variante>__<modelo>`) y calcula F1 macro y F1
    Discontinuo con `core.stats.cluster_bootstrap` por `id_paciente`. Las diferencias pareadas se calculan sobre esa
    misma tabla, con las mismas remuestras de pacientes. Escribe `reports/metrics/cv.json` con `particiones_sha256`.
  - `run_final(reason)`: (1) comprueba que existen y cargan todos los modelos finales de la lista congelada;
    (2) llama **una vez** a `open_holdout("eventos_caracteristicas", reason)`; (3) evalúa intra e inter por separado;
    (4) escribe `reports/metrics/final.json`. El paso 1 va antes del 2 porque el acceso se registra al abrir, aunque
    después falle algo.
- `evaluation/figura.py`: `figura_principal(conjunto: Literal["cv", "inter"]) -> matplotlib.figure.Figure`. Lee con
  `core.runs.read_metrics` (sección 9): `cv.json` o la parte inter de `final.json`, nunca los dos. Eje X: 4 ms, 8 ms,
  16 ms, 32 ms, Baseline (62 variables), Multiescala; dos barras por variante (F1 macro y F1 Discontinuo); eje Y de
  0 % a 100 %; barras de error con el IC 95 %; el título dice el conjunto y avisa si `synthetic_demo` es `true`.
  La guarda en `reports/figures/` con `core.runs.save_figure`.

Formato mínimo de `metrics` en `cv.json` y `final.json` (propuesto):

```json
{
  "conjunto": "cv_anidada | prueba_inter | prueba_intra",
  "particiones_sha256": "…",
  "variantes": {"ms04": {"gradient_boosting": {"f1_macro": {"estimate": 0.0, "low": 0.0, "high": 0.0, "clusters": 0, "reps": 0},
                                               "f1_discontinuo": {"…": "…"}, "n_eventos": 0, "n_pacientes": 0}}},
  "pareadas": {"ms04__gradient_boosting - base62__gradient_boosting": {"f1_discontinuo": {"estimate": 0.0, "low": 0.0, "high": 0.0}}}
}
```

## 8. Notebooks (capa de presentación)
Los notebooks no definen lógica de datos, características, particiones ni métricas, y no crean `LayerIO` (con
`__name__ == "__main__"` falla). Llaman funciones del paquete y leen `reports/metrics/`. Ninguno abre el conjunto final:
eso solo ocurre con `make final`.

`notebooks/COMIA_01_Baseline.ipynb` (SPR-009):
1. Preparación: versión del paquete, commit, `particiones_sha256`, configuración `config/experiments/comia_01_baseline.toml`.
2. Datos: conteos por partición oficial y clase (solo train en detalle; de la prueba, solo conteos).
3. Verificación de `describir_evento`: ejemplos con señales sintéticas (512 muestras por cuadro, duración real, último
   cuadro, 62 variables, sin NaN, evento vacío).
4. Último cuadro original contra anclado.
5. CV anidada: regresión logística, XGBoost, Gradient Boosting y la línea base trivial de G2.
6. Resultados desde `reports/metrics/cv.json` y comparación con la referencia histórica, sin afirmar equivalencia.

`notebooks/COMIA_02_Multiscale.ipynb` (SPR-010):
1. Preparación (igual que COMIA_01; mismo `particiones_sha256`).
2. `obtener_cuadros` en las seis escalas sobre un evento de ejemplo del train.
3. Las 7 variables por cuadro, por clase, solo en train.
4. CV anidada de Gradient Boosting por escala, concatenación y base 62.
5. Figura principal con `figura_principal("cv")`.
6. Después de G4, y solo leyendo `final.json`: `figura_principal("inter")`.

## 9. Extensiones de `core/` necesarias (tarea nueva para coder, antes de SPR-004)
Sin ellas, la arquitectura choca con los controles actuales:

| Extensión | Por qué hace falta (observado) | Contrato |
|---|---|---|
| Tipo `array` en `core/contracts.py` | `TYPE_CHECKS` solo admite string, integer, number, boolean, date y timestamp; otro tipo lanza `ContractError`, y una columna sin contrato invalida la tabla. `silver/eventos.senal` no se puede escribir hoy | `logicalType: array`, cada valor es lista o `np.ndarray` 1-D numérico y finito; opciones `minItems` y `maxItems` |
| `core/lectores.py`: `leer_wav(path) -> pd.DataFrame` y `leer_json(path) -> pd.DataFrame` | V05 marca `open`, `read_text` y similares fuera de `ingestion` y `core`; `wave.open` dentro de `transformations` falla la validación. La política dice que `core` es el único que toca archivos | Se pasan como `reader` a `LayerIO.read_raw`; una fila por archivo; el WAV se lee con `wave` (el notebook indica que otros lectores rechazan la cabecera); error explícito si no es mono, 16 bits, 8 kHz |
| `core/runs.py`: `read_metrics(name) -> dict` y `save_figure(name, fig) -> Path` | `evaluation` no puede leer JSON ni escribir archivos directamente (V05) | `read_metrics` devuelve `metrics` y `run`; `save_figure` guarda PNG en `reports/figures/` con su procedencia |

Quién: `coder` (policy.toml solo le da a ese rol escritura en `src/**` fuera de las carpetas de componentes). Esto no
cambia `policy.toml` ni `validate.py`.

## 10. Dependencias nuevas (para SPR-007, mlops)
| Paquete | Para qué | Dónde |
|---|---|---|
| `scipy` | `rfft`, `rfftfreq` y `dct` de las 30 variables por cuadro (las usa el notebook de antecedentes) | `dependencies` |
| `xgboost` | Modelo del Experimento 1 | `dependencies` |
| `matplotlib` | Figura principal | `dependencies` |
| `jupyter` o `ipykernel` + `nbformat` | Ejecutar COMIA_01 y COMIA_02 | extra opcional `notebooks` |

No hace falta una biblioteca de lectura de WAV: se usa `wave` de la biblioteca estándar. `scikit-learn`, `pandas`,
`numpy` y `pyarrow` ya están. `shap` queda fuera: la interpretación no está en los Experimentos 1 y 2. Se recomienda
fijar versiones exactas en el archivo de bloqueo; `gold/particiones` se guarda justamente para no depender de que
`StratifiedGroupKFold` dé lo mismo en otra versión.

## 11. Fallas probables
| Falla | Cómo se detecta | Recuperación |
|---|---|---|
| La descarga no coincide con el commit | `ingestion` compara cada archivo con el hash de blob de git del árbol del commit | No entra nada a bronze; se descarga de nuevo |
| Archivos de bronze de commits distintos | `transformations` compara el commit en `origin` de todos los registros | La carga se detiene |
| WAV que no es 8 kHz mono 16 bits (o puntero de Git LFS) | `core.lectores.leer_wav` lanza error; la grabación va a cuarentena con motivo | Se revisa la fuente; si la cuarentena supera `maxQuarantineRate`, la carga se detiene |
| Nombre de archivo con otro formato | Patrón en el contrato de `id_grabacion`; prueba de SPR-004 | Cuarentena; la regla real se documenta en `docs/data_card.md` |
| Evento vacío o fuera de la grabación | Contrato de `silver/eventos` (`n_muestras >= 1`) | Cuarentena con motivo; `obtener_cuadros` además lanza `ValueError` |
| NaN o infinito en una característica | El extractor lanza `ValueError`; el contrato gold marca las columnas como requeridas | Se corrige el extractor; gold no se escribe a medias (escritura atómica) |
| Particiones distintas entre variantes | `features/particiones.py` falla si la tabla recalculada difiere; `particiones_sha256` en cada métrica | Se investiga antes de comparar variantes |
| Paciente de inter en train | `assert_disjoint` sobre train + inter | `BLOCKED`: la prueba principal no sería independiente |
| `run_final` falla después de abrir el conjunto final | El acceso ya quedó en `.harness/holdout_log.jsonl` | Comprobación previa de modelos (sección 7.2) y prueba de `run_final` con gold sintético **solo** en la carpeta temporal de pruebas (`DS_PROJECT_ROOT`), donde todo bronze es sintético y `is_demo()` es verdadero. En el repositorio real `is_demo()` es falso y cada llamada cuenta. Un segundo acceso exige enmienda de la persona |
| `features` obtiene permisos de bronze a través de `transformations` | Prueba AST de la sección 6.2 | Se mueve la función al módulo puro |

## 12. Supuestos que se validan con datos
1. Resuelto: las fuentes de bronze son las cinco de la sección 4.1, bajo `sprsound/BioCAS2022/` (observado en
   `docs/data_pipeline.md` sección 3, SPR-003). Se ingirió solo la entrega BioCAS2022 por decisión de la persona.
2. Los WAV son audio y no punteros de Git LFS (bronze ocupa 0.439 GiB, compatible con audio; la lectura de cabeceras en
   SPR-004 lo confirma archivo por archivo).
3. Ningún nombre de grabación aparece en intra y en inter a la vez (observado por SPR-003: intersección vacía entre
   `inter_test_json` e `intra_test_json`; SPR-005 lo audita).
4. La señal de los eventos cabe en memoria (≈ 0.5 GB inferido; SPR-004 lo mide y lo registra en
   `reports/pipeline_quality.md`). Si no cabe, se guarda la señal por grabación en lugar de por evento; se registra en un
   ADR.
5. Grabaciones y pacientes del commit actual coinciden con el notebook (2,683 y 292; observado en bronze). Falta
   comprobar los 9,089 eventos (SPR-004/SPR-005). Si difieren, las cifras históricas solo quedan como referencia
   (`docs/project_plan.md`).

## 13. Cuándo cambiar de motor
`LayerIO.path()` entrega la ruta con permisos ya comprobados a DuckDB, Polars o Spark. Se cambia cuando una medición
muestra que el motor actual no alcanza, no antes. Registra la medición en un ADR.
