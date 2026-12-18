# Notas de implementación

## SPR-017: extensiones de `core/` (docs/architecture.md, sección 9)

Fecha: 2026-12-17. Rol: coder. Handoff: `.harness/handoffs/SPR-017-coder-1.json`.

### Qué cambió
1. `src/sprsound_multiscale/core/contracts.py`: nuevo `logicalType: array`.
   - Nivel tabla: la columna debe ser de dtype `object` (o toda nula); otro dtype invalida la tabla, como los demás tipos.
   - Nivel fila: cada valor no nulo debe ser `list` o `np.ndarray`, 1-D, de enteros o reales (bool, texto, `None`
     dentro de la lista y complejos se rechazan) y finito. Un valor que no cumple marca su fila con el motivo.
   - Opciones: solo `minItems` y `maxItems`. Otra opción, o `unique`, `primaryKey`, `enum` o `relationships` sobre un
     array, lanza `ContractError` (no se ignoran en silencio).
   - Nulos: solo invalidan la fila si la propiedad es `required`, igual que en los otros tipos.
   - Sin cambios para los tipos existentes: `minItems` en una columna `integer` sigue lanzando "no está soportada".
2. `src/sprsound_multiscale/core/lectores.py` (nuevo): `leer_wav(path)` y `leer_json(path)`, una fila por archivo, para
   `LayerIO.read_raw(fuente, reader=...)`.
   - `leer_wav` → `id_grabacion` (nombre sin extensión), `fs`, `n_muestras`, `senal` (`np.ndarray` float32 =
     int16 / 32768, en [-1, 1), sin centrar ni recortar). Usa `wave`. Rechaza: puntero de Git LFS, archivo que no es
     WAV, formato distinto de mono / 16 bits / 8000 Hz / sin compresión, y archivo truncado (menos bytes que los que
     declara la cabecera).
   - `leer_json` → `id_grabacion`, `anotacion_grabacion` (`record_annotation`, o `recording_annotation` si la primera
     no existe; nulo si no hay ninguna), `anotacion_eventos` (la lista `event_annotation` tal cual, sin convertir los
     `start`/`end`, que en SPRSound son texto). Rechaza: JSON ilegible, raíz que no es objeto, `event_annotation` que no
     es lista, y las dos claves de anotación presentes con valores distintos.
   - Los errores son `LecturaError(ValueError)`.
3. `src/sprsound_multiscale/core/runs.py`: `read_metrics(name)` devuelve `{"metrics", "run"}` de un archivo de
   `write_metrics`; `save_figure(name, fig)` llama `fig.savefig(path, format="png")` en `reports/figures/<name>.png` y
   escribe `<name>.json` con `sha256` y `run` (`provenance()`), igual que `save_model`. No importa matplotlib. Los dos
   rechazan nombres con carpetas (`../x`, `a/b`). `write_metrics`, `save_model` y `load_model` no cambiaron.
4. `tests/unit/test_core_extensiones.py` (nuevo): 30 pruebas positivas y negativas; WAV y JSON sintéticos en
   `tmp_path`; métricas y figuras en el `sandbox`.

### Decisiones y su razón
- `LecturaError` en lugar de devolver una fila con motivo: un lector no decide la cuarentena. Consecuencia para
  SPR-004: `read_raw` concatena todos los archivos y una excepción detiene la lectura completa. Para mandar a cuarentena
  una grabación ilegible (docs/architecture.md, sección 11), `transformations` debe envolver el lector, capturar
  `LecturaError` y producir una fila con el motivo.
- La señal se devuelve en float32 para coincidir con el notebook y con `silver/eventos.senal`.
- Comprobación de truncado: añadida porque `wave.readframes` devuelve menos bytes sin avisar; sin ella el
  `n_muestras` de la cabecera no coincidiría con `len(senal)`.

### Comandos ejecutados
Ver evidencia en el handoff. Lectura de referencia (solo lectura, sin escribir en data/) de un WAV y un JSON reales de
bronze: el WAV dio fs 8000, 73 728 muestras, float32; el JSON dio 3 eventos.
