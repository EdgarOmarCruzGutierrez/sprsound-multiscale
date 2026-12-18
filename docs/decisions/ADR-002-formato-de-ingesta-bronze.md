# ADR-002: bronze guarda cada WAV y JSON de SPRSound por separado, con el commit en el manifiesto

- **Fecha y autor:** 2026-12-17, Architect (SPR-002)
- **Estado:** aceptada por EdgarOmarCruzGutierrez en el chat de la sesión principal, 2026-12-17
- **Tipo:** arquitectura

## Contexto
1. `LayerIO.ingest(file, source, origin, license, synthetic)` copia **un archivo** a
   `bronze/<source>/<sha256[:12]>/<nombre>` y registra en `data/manifests/bronze.json`: SHA-256, tamaño, `source`,
   `origin`, licencia y fecha. No tiene un campo propio para el commit (observado en `core/layers.py`, líneas 77-104).
2. La ruta de destino conserva solo el nombre del archivo, no su carpeta. En SPRSound la carpeta del JSON es la que
   dice si un archivo es train, inter o intra (`BioCAS2022/train2022_json`, `BioCAS2022/test2022_json/inter_test_json`,
   `BioCAS2022/test2022_json/intra_test_json`). Los WAV de prueba de inter e intra comparten `BioCAS2022/test2022_wav`,
   así que la carpeta del WAV de prueba no define la partición. Observado en `docs/data_pipeline.md` sección 3.
3. `LayerIO.read_raw(source, reader)` lee todos los archivos de una fuente, comprueba el SHA-256 de cada uno y agrega
   `_source_file` (observado, líneas 106-118).
4. `validate.py` (V05) marca `open`, `read_text`, `read_bytes` y similares en cualquier componente salvo `ingestion` y
   `core`.
5. Volumen (observado en el notebook de antecedentes): 2,683 grabaciones, cada una con un WAV y un JSON del mismo nombre;
   8.16 h de audio a 8 kHz y 16 bits, ≈ 0.47 GB de muestras (inferido: 8.16 × 3,600 × 8,000 × 2 bytes).
6. SPR-003 (en curso, en paralelo) ya implementó en `src/sprsound_multiscale/ingestion/ingest.py` una ingesta por archivo
   con `source = "sprsound/<carpeta>"`, `origin = "<repo_url>@<commit>:<ruta relativa>"` y comprobación previa contra
   el hash de blob de git del árbol del commit (observado en el código; no se ejecutó en esta tarea).

## Opciones
| Opción | A favor | En contra |
|---|---|---|
| **A. Cada WAV y JSON por separado, `source = "sprsound/<carpeta oficial>"`, commit en `origin`** (elegida) | Usa `LayerIO.ingest` y `read_raw` tal como están. La carpeta oficial queda en `source` y en la ruta de bronze. Cada archivo se puede comprobar contra el hash de blob de git del commit. `read_raw` verifica cada archivo al leer | ≈ 5,400 registros en el manifiesto (inferido: 2,683 JSON + 2,683 WAV más archivos sueltos). Varias llamadas a `read_raw`, una por carpeta |
| B. Un solo archivo comprimido del commit (`<repo>/archive/<commit>.zip`) | Un registro en el manifiesto; el hash cubre todo el snapshot | El zip de GitHub no se puede comprobar archivo por archivo contra el árbol de git. `transformations` tendría que abrir el zip, que V05 marca; habría que agregar un lector a `core`. Incluye contenido que no se usa (detección, artículo). Las carpetas solo existen dentro del zip |
| C. Por archivo, con una sola fuente `sprsound` | Manifiesto más simple | Se pierde la carpeta (contexto 2): no se distingue intra de inter sin leer el `origin`, que `read_raw` no expone |

## Decisión
1. Bronze guarda cada archivo tal como viene, sin renombrar ni convertir. Fuente: `sprsound/<ruta completa de la
   carpeta en el repositorio>`. Fuentes reales (observadas en `docs/data_pipeline.md` sección 3):
   `sprsound/BioCAS2022/train2022_wav`, `sprsound/BioCAS2022/train2022_json`, `sprsound/BioCAS2022/test2022_wav`,
   `sprsound/BioCAS2022/test2022_json/inter_test_json` y `sprsound/BioCAS2022/test2022_json/intra_test_json`.
   La partición oficial y el subconjunto se asignan en silver por igualdad exacta con la fuente del **JSON**
   (`docs/architecture.md` sección 4.1); `sprsound/BioCAS2022/test2022_wav` no define partición.
2. Registro del commit en `data/manifests/bronze.json`: `origin = "https://github.com/SJTU-YONGFU-RESEARCH-GRP/SPRSound@<commit de 40 caracteres>:<ruta relativa>"`.
   El commit también queda en `config/sources.toml` y en `docs/data_pipeline.md` (SPR-003). No se cambia la firma de
   `LayerIO.ingest`.
3. Antes de copiar, la ingesta comprueba el lote completo contra el árbol del commit (hash de blob de git). Un lote
   incompleto o distinto no entra.
4. `transformations` lee con `read_raw("sprsound/BioCAS2022/<carpeta>", reader=core.lectores.leer_json | leer_wav)`
   (`docs/architecture.md`, sección 9), extrae el commit de `origin` con `core.layers.manifest("bronze")`, falla si hay
   más de un commit y lo copia en `silver/grabaciones.commit_fuente`.
5. Se ingieren las carpetas de clasificación que usa el plan y los archivos de licencia y README. Lo que no se ingiere se
   documenta en `docs/data_pipeline.md`. Si el commit trae entregas de prueba posteriores a 2022, no entran al protocolo
   sin una decisión de la persona y de SPR-006.

## Consecuencias
- La ingesta de SPR-003 ya sigue esta decisión (5,369 archivos de BioCAS2022, commit `bca1e514…`, según
  `docs/data_pipeline.md`); no requiere cambios por este ADR.
- Si los WAV estuvieran en Git LFS, el hash de blob de git correspondería al puntero y no al audio. `leer_wav` lo detecta
  (no es un WAV válido) y la grabación va a cuarentena; si son todas, la carga se detiene.
- Reversión: pasar a la opción B exige una ingesta nueva y reconstruir silver. Bronze no se borra; los archivos actuales
  quedarían en el manifiesto y su retiro requiere autorización de la persona.
