# Calidad de la canalización: silver de SPRSound BioCAS2022 (SPR-004)

Generado por código desde `data/02_silver/`, `data/quarantine/` y `data/manifests/` (código: commit `39b7a69` más los cambios de SPR-004). Cifras observadas en una ejecución de `.harness/py -m sprsound_multiscale.pipeline run transform`.

## 1. Filas por tabla

| Tabla | Filas de entrada | Válidas | Cuarentena | ¿Entrada = válidas + cuarentena? | Versión del contrato | SHA-256 (12) |
|---|---|---|---|---|---|---|
| silver/grabaciones | 2,683 | 2,683 | 0 | sí | 1.0.0 | `4463a2720f1b` |
| silver/eventos | 9,089 | 9,089 | 0 | sí | 1.0.0 | `5b876906d40d` |

Motivos de cuarentena:

- `grabaciones`: ninguno (0 filas; no existe `data/quarantine/grabaciones.parquet`)
- `eventos`: ninguno (0 filas; no existe `data/quarantine/eventos.parquet`)

## 2. Conciliación bronze → silver

| Comprobación | Bronze | Silver |
|---|---|---|
| WAV | 2,683 archivos | 2,683 grabaciones con WAV |
| JSON | 2,683 archivos | 2,683 grabaciones con JSON |
| Documentación (LICENSE, README.md, BioCAS2022/README.md) | 3 archivos | 0 filas (excluidas de forma explícita) |
| Total de archivos | 5,369 | 2,683 + 2,683 + 3 = 5,369 |
| Eventos | 9,089 = suma de `n_eventos` (longitud de `event_annotation`) | 9,089 filas en silver/eventos |
| Commit de la fuente | 1 distinto(s) en `origin` | `bca1e51422a42a042441010081519610ef3845d0` en todas las filas: True |

## 3. Partición oficial (de la carpeta del JSON)

| particion_oficial | subconjunto | Grabaciones | Pacientes | Eventos |
|---|---|---|---|---|
| test | inter | 355 | 41 | 1,429 |
| test | intra | 379 | 162 | 1,004 |
| train | — | 1,949 | 251 | 6,656 |

Pacientes de inter que están en train: 0. Pacientes de intra que están en train: 162 de 162 (propio de la fuente; ADR-001).

## 4. Eventos por tipo y clase (todas las particiones)

| tipo_evento | clase | Eventos | En grabaciones de mala calidad |
|---|---|---|---|
| Normal | Normal | 6,887 | 0 |
| Fine Crackle | Discontinuo | 1,167 | 0 |
| Wheeze | Continuo | 865 | 0 |
| Coarse Crackle | Discontinuo | 66 | 0 |
| Rhonchi | Continuo | 53 | 0 |
| Wheeze+Crackle | — (mixto) | 34 | 0 |
| Stridor | Continuo | 17 | 0 |

Banderas (no filtran filas): `es_mixto` = 34 eventos; `grabacion_mala_calidad` = 0 eventos; `mala_calidad` = 187 grabaciones.

## 5. Rangos observados

| Variable | Mínimo | Mediana | Máximo |
|---|---|---|---|
| `grabaciones.duracion_s` | 0.304 | 9.216 | 15.36 |
| `grabaciones.edad_anios` | 0.2 | 5.1 | 16.2 |
| `eventos.duracion_real_s` | 0.126 | 1.22 | 7.152 |
| `eventos.n_muestras` | 1008 | 9760 | 5.722e+04 |

Eventos con menos de 512 muestras (64 ms; el notebook los rellenaba con ceros hasta 512 para Welch): 0. En silver no se rellenan: `duracion_real_s = n_muestras / 8000`.

Nulos en columnas requeridas de filas válidas: grabaciones 0, eventos 0. `clase` nula en 34 eventos; coincide fila a fila con `es_mixto`: True.

## 6. Recursos (medidos)

Una ejecución de la etapa `transform` en el equipo local (macOS): 9.58 s de reloj y memoria máxima 2.44 GB (`/usr/bin/time -l`). Tamaño en disco: grabaciones 0.18 MiB, eventos 204.2 MiB.
