# Canalización de datos: SPRSound

Estado (2026-12-17, SPR-004): **bronze contiene la entrega BioCAS2022 de SPRSound**, 5 369 archivos verificados contra
el árbol de git del commit fijado, y **silver contiene `grabaciones` (2 683 filas) y `eventos` (9 089 filas)**, sin
cuarentena (sección 6). Decisión de alcance de la persona responsable (`project.toml [data].sources`): solo
BioCAS2022, por comparabilidad con los resultados previos. Formato de bronze según ADR-002 (opción A).

## 1. Fuente

| Campo | Valor | Cómo se obtuvo |
|---|---|---|
| Repositorio | https://github.com/SJTU-YONGFU-RESEARCH-GRP/SPRSound | `project.toml [data]` |
| Rama | `main` (rama por defecto) | API `repos/...` |
| Commit | `bca1e51422a42a042441010081519610ef3845d0` (fecha de commit 2026-07-23T15:13:00Z, mensaje "Add files via upload") | API `commits/main`, consultada 2026-12-17; `git rev-parse HEAD` de la descarga |
| Licencia | CC BY 4.0 (`license.spdx_id = CC-BY-4.0`); archivo `LICENSE` del commit ingerido | API `repos/...` |
| Fecha de descarga | 2026-12-17 (ingesta iniciada 2026-12-17T22:31:33Z) | reloj del equipo |
| Listado del árbol | `git/trees/bca1e514…?recursive=1`, `truncated = false`, 35 676 archivos; SHA-256 del JSON `bcc6b8cbbf5e8e257c6897f095e3d5eb42e0ec3477c16fffb8a7d65a2fb69692` | API; copia fuera del repositorio |

## 2. Qué entra y qué no

| Entra a bronze | No entra (motivo) |
|---|---|
| `BioCAS2022/train2022_wav`, `train2022_json`, `test2022_wav`, `test2022_json/{inter,intra}_test_json` | `Classification/`: vista duplicada de BioCAS2022 (train y test) y BioCAS2023 (mismos conteos y tamaños); se ingiere una sola vista |
| `BioCAS2022/README.md`, `README.md`, `LICENSE` (documentación y licencia, ADR-002 decisión 5) | `BioCAS2023/`, `BioCAS2024/`, `BioCAS2025/`: fuera del alcance decidido |
| | `Detection/`, `Compression/`: otras tareas del desafío |
| | `Patient Summary/*.csv`: están en la raíz, no en BioCAS2022, y silver no los necesita: id de paciente, edad, sexo y punto de auscultación vienen en el nombre de archivo (README de BioCAS2022). Si SPR-004/SPR-005 los necesitan, requieren una ingesta nueva |
| | PDF, `example/`, `scripts/`: no son datos; `scripts/` no se descargó ni se ejecutó |

## 3. Conteos de lo ingerido (calculados por código sobre `data/manifests/bronze.json`)

| Fuente en bronze | Tipo | Archivos |
|---|---|---|
| `sprsound/BioCAS2022/train2022_wav` | wav | 1 949 |
| `sprsound/BioCAS2022/train2022_json` | json | 1 949 |
| `sprsound/BioCAS2022/test2022_wav` (inter + intra juntos) | wav | 734 |
| `sprsound/BioCAS2022/test2022_json/inter_test_json` | json | 355 |
| `sprsound/BioCAS2022/test2022_json/intra_test_json` | json | 379 |
| `sprsound/BioCAS2022` | md (README) | 1 |
| `sprsound` | `README.md`, `LICENSE` | 2 |
| **Total** | | **5 369** (0.439 GiB) |

Comprobaciones por código sobre el manifiesto:
1. Todos los registros: `synthetic = false`, `license = "CC BY 4.0"`, `origin` empieza con
   `https://github.com/SJTU-YONGFU-RESEARCH-GRP/SPRSound@bca1e51422a42a042441010081519610ef3845d0:`.
2. Nombres (sin extensión) de `train2022_wav` = nombres de `train2022_json`.
3. Nombres de `test2022_wav` = unión de `inter_test_json` e `intra_test_json`; intersección inter ∩ intra vacía.
4. La partición inter/intra de los WAV de prueba solo la da la subcarpeta del JSON (silver, SPR-004).

Conciliación fuente → bronze: el listado del commit tiene 5 367 archivos bajo `BioCAS2022/` más `LICENSE` y
`README.md` = 5 369; la ingesta comprobó uno por uno el hash de blob de git (0 faltantes, 0 sobrantes, 0 distintos) y
copió 5 369. No hubo rechazos.

## 4. Linaje y contrato de bronze

```text
GitHub SPRSound @ bca1e514  --(descarga parcial, git sparse-checkout, fuera del repo)-->  $SPRSOUND_DIR
   --(ingestion.ingest.run, mode = "sprsound", verificación contra $SPRSOUND_TREE_JSON)-->
   bronze/sprsound/<carpeta de origen>/<sha256[:12]>/<nombre original>  +  data/manifests/bronze.json
```

| Campo del manifiesto | Valor |
|---|---|
| `source` | `sprsound/<carpeta de origen>` con la ruta completa en la fuente (p. ej. `sprsound/BioCAS2022/test2022_json/inter_test_json`). ADR-002 pone como ejemplo `sprsound/test_json/inter_test_json`; aquí se conserva también el prefijo `BioCAS2022/` |
| `origin` | `<repo_url>@<commit>:<ruta relativa en la fuente>` |
| `license` | `CC BY 4.0` |
| `synthetic` | `false` |

Reglas:
1. Archivos tal como vienen de la fuente: ni renombre, ni filtro, ni corrección.
2. Lote completo o nada: antes de copiar se comprueba que existan las carpetas configuradas, que cada archivo coincida
   con su hash de blob de git según el listado del árbol del commit y que no falte ni sobre ninguno.
3. **La verificación contra el commit es obligatoria** (ADR-002, decisión 3; SPR-018). En `mode = "sprsound"`,
   `ingestion.ingest.run()` lanza `SourceError` y no copia nada si:
   - `SPRSOUND_TREE_JSON` no está definida, apunta a un archivo que no existe o no tiene la forma de
     `git/trees` (objeto con la lista `tree`);
   - el listado está truncado (`truncated = true`);
   - la descarga es un repositorio git (tiene `.git`) y `git rev-parse HEAD` no es el `commit` de
     `config/sources.toml`. Si la descarga no tiene `.git`, la única comprobación es el listado.

   Cómo se proporciona el listado: es la respuesta JSON de
   `https://api.github.com/repos/SJTU-YONGFU-RESEARCH-GRP/SPRSound/git/trees/<commit>?recursive=1`, guardada en un
   archivo fuera del repositorio (comando `curl` de la sección 5); su ruta va en la variable de entorno que indica
   `tree_listing_env` en `config/sources.toml` (hoy `SPRSOUND_TREE_JSON`). `ingest_sprsound()` también exige el
   listado cuando se llama directamente. Pruebas: `tests/unit/test_ingestion.py::test_run_without_tree_listing_leaves_bronze_unchanged`
   (compara manifiesto y archivos de bronze antes y después) y las demás pruebas negativas de SPR-018.

   Límite conocido: el listado de `git/trees` trae el hash del árbol, no el del commit, así que el código no puede
   comprobar por sí solo que el listado corresponde al commit configurado; esa correspondencia la garantiza la URL con
   la que se obtiene y, si existe `.git`, la comprobación de HEAD.
4. Idempotencia: repetir la ingesta no cambia el manifiesto. Observado sobre los datos reales: SHA-256 de
   `bronze.json` `13eabe58…bd58` antes y después de una segunda ejecución; prueba
   `tests/unit/test_ingestion.py::test_repeated_ingestion_does_not_change_manifest`.
5. Reintentos: la descarga es manual; repetirla solo ante fallas de red transitorias, máximo 3 veces. Un lote que no
   pasa las reglas 2 y 3 no entra.

## 5. Reproducir

Se ejecutó así (2026-12-17), con `$DIR` un directorio nuevo y vacío fuera del repositorio:

```bash
git clone --filter=blob:none --no-checkout --sparse https://github.com/SJTU-YONGFU-RESEARCH-GRP/SPRSound "$DIR"
git -C "$DIR" sparse-checkout set --no-cone /LICENSE /README.md /BioCAS2022/
git -C "$DIR" checkout --detach bca1e51422a42a042441010081519610ef3845d0
curl -s "https://api.github.com/repos/SJTU-YONGFU-RESEARCH-GRP/SPRSound/git/trees/bca1e51422a42a042441010081519610ef3845d0?recursive=1" -o "$TREE"
SPRSOUND_DIR="$DIR" SPRSOUND_TREE_JSON="$TREE" .harness/py -m sprsound_multiscale.pipeline run ingest
```

Espacio observado: descarga 717 MiB (`.git` 247 MiB), bronze 0.439 GiB; total ≈ 1.14 GiB.

`config/sources.toml` queda en `mode = "sprsound"`: con `mode = "demo"`, `make pipeline` volvería a meter la demo
sintética en bronze. Desde SPR-004 la prueba de integración (`tests/integration/test_case.py`) recorre ingesta y silver
con una miniatura inventada de BioCAS2022.

## 6. Silver (SPR-004)

Código: `src/sprsound_multiscale/transformations/build.py`. Contratos: `contracts/silver/grabaciones.odcs.yaml` y
`contracts/silver/eventos.odcs.yaml` (v1.0.0). Columnas y reglas: `docs/architecture.md` secciones 4.1 y 4.2. Se
reproduce con `.harness/py -m sprsound_multiscale.pipeline run transform` (las etapas features, train y evaluate siguen
siendo las de la demo hasta SPR-009; `make pipeline` completo falla en features).

### 6.1 Linaje

```text
bronze sprsound/BioCAS2022/train2022_json                     --leer_json-->  partición train
bronze sprsound/BioCAS2022/test2022_json/inter_test_json      --leer_json-->  partición test, subconjunto inter
bronze sprsound/BioCAS2022/test2022_json/intra_test_json      --leer_json-->  partición test, subconjunto intra
bronze sprsound/BioCAS2022/train2022_wav, test2022_wav        --leer_wav--->  señal (no define partición)
   --unión 1 a 1 por (grupo train|test, id_grabacion)-->  silver/grabaciones  --segmentos por evento-->  silver/eventos
bronze sprsound (LICENSE, README.md), sprsound/BioCAS2022 (README.md)  -->  excluidas de forma explícita, sin filas
```

| Tabla | Grano | Llave | Entrada | Filas de entrada | Válidas | Cuarentena |
|---|---|---|---|---|---|---|
| `silver/grabaciones` | grabación | `id_grabacion` | 5 fuentes de bronze | 2 683 | 2 683 | 0 |
| `silver/eventos` | evento | `id_evento`; FK `id_grabacion` → grabaciones | JSON + WAV unidos | 9 089 | 9 089 | 0 |

Detalle, conciliación y rangos: `reports/pipeline_quality.md` (generado por código).

### 6.2 Reglas

1. **Fuentes.** La partición se asigna por igualdad exacta de la fuente del JSON. Una fuente que no está en la tabla de
   6.1, un `origin` sin commit o más de un commit en bronze lanzan `TransformacionError` y no se escribe nada.
2. **Nombre de archivo (regla real, verificada).** `paciente_edad_género_punto_número`, patrón
   `[0-9]+_[0-9]+(\.[0-9]+)?_[01]_p[1-4]_[0-9]+`; género 0 = masculino, 1 = femenino. Los 5 366 WAV y JSON de bronze lo
   cumplen (0 excepciones, comprobado por código sobre el manifiesto). Un nombre que no lo cumple va a cuarentena con
   motivo `nombre mal formado`; prueba `tests/unit/test_transformations.py::test_malformed_name_is_rejected`.
3. **Archivos ilegibles.** `lector_seguro` envuelve `leer_wav` y `leer_json`; un `LecturaError` se convierte en una
   fila con su texto en `motivo_rechazo` y la carga sigue. Los eventos de una grabación en cuarentena también van a
   cuarentena (`grabación en cuarentena`), para que eventos de entrada = suma de `n_eventos`.
4. **`motivo_rechazo`.** Columna de texto, nula en filas válidas; el contrato la limita a longitud 0, así que una fila
   con motivo va a cuarentena. En `data/quarantine/<tabla>.parquet` la columna conserva el motivo detallado y `_reason`
   el resumen del contrato.
5. **Segmentos.** `inicio_muestra = int(inicio_ms * fs / 1000)`, `fin_muestra` igual y exclusivo; la señal se centra con
   la media de su grabación (float32) y no se rellena: `duracion_real_s = n_muestras / fs`. Cuarentena si
   `fin_ms <= inicio_ms`, si el evento sale de la grabación, si `start`/`end` no son enteros o si el tipo no es uno de
   los 7 conocidos.
6. **Banderas, no filtros.** `es_mixto` (Wheeze+Crackle, `clase` nula), `mala_calidad` y `grabacion_mala_calidad`. La
   exclusión la aplica `features` según G2 (SPR-006). Observado: las 187 grabaciones `Poor Quality` no tienen eventos,
   así que hoy `grabacion_mala_calidad` es falsa en los 9 089 eventos.
7. **Límite de cuarentena.** `maxQuarantineRate = 0.01` en ambas tablas: si más del 1 % de las filas es inválido, la
   escritura se detiene (después de guardar la cuarentena para revisarla).
8. **Reproceso.** Idempotente: repetir la etapa con el mismo bronze produce los mismos SHA-256 de silver (prueba
   `tests/integration/test_case.py::test_pipeline_end_to_end_until_silver`). No hay reintentos: los archivos son locales.

### 6.3 Recursos

Medido una vez en el equipo local: 9.6 s y 2.44 GB de memoria máxima para toda la etapa (todas las señales caben en
memoria; `scale = "memory"`). `eventos.parquet` ocupa 204 MiB.
