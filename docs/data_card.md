# Tarjeta de datos

Responsable: Data Auditor. La exige G1. Auditoría completa: `reports/data_integrity.md` (SPR-005, 2026-12-18).

| Campo | Valor |
|---|---|
| Fuente y versión | SPRSound (SJTU), `github.com/SJTU-YONGFU-RESEARCH-GRP/SPRSound`, commit `bca1e51422a42a042441010081519610ef3845d0`, solo la entrega BioCAS2022: 2,683 pares WAV + JSON |
| Periodo y población | 292 pacientes pediátricos (152 M, 140 F) del servicio de respiratorio pediátrico del Shanghai Children's Medical Center, grabados con estetoscopio Yunting modelo II. Edad observada: 0.2 a 16.2 años. Periodo de recolección: el README no lo indica (no verificado) |
| Licencia y usos permitidos | CC BY 4.0 (archivo `LICENSE` en bronze): analizar y redistribuir con atribución. No se envía audio a modelos externos (`project.toml`) |
| Unidad independiente y clave | Paciente, `id_paciente`. Grabaciones y eventos son medidas repetidas del mismo paciente |
| Cómo se generó la etiqueta o el desenlace | Anotación de la fuente en dos niveles: grabación (`Normal`, `CAS`, `DAS`, `CAS & DAS`, `Poor Quality`) y evento (7 tipos con inicio y fin en ms). El README no dice quién anotó ni con qué acuerdo entre anotadores (no verificado) |

Los hashes y conteos por capa están en `data/manifests/`.

## Regla de `id_paciente`

Nombre de archivo: `paciente_edad_género_punto_número`. `id_paciente` es el primer campo, guardado como texto.

| Partición | Ejemplo | `id_paciente` |
|---|---|---|
| train | `40069321_15.3_0_p1_981` | `40069321` |
| inter | `40512331_8.1_1_p1_3544` | `40512331` |
| intra | `40638274_9.7_1_p1_1696` | `40638274` |

Evidencia:
1. La regla es la que publica el README de BioCAS2022, y los 2,683 nombres la cumplen.
2. Da 292 IDs únicos, todos de 8 dígitos, sin ceros a la izquierda.
3. Los 292 IDs son los mismos 292 de `Patient Summary/SPRSound_patient_summary.csv` del mismo commit, con el mismo
   género en los 292 y una edad dentro del rango de sus grabaciones en los 292.
4. 11 pacientes tienen más de una edad en los nombres (diferencia máxima 0.2 años). Por eso la edad no forma parte de la
   clave.

## Clases

| `clase` | Tipos de evento | train | intra | inter | Total |
|---|---|---|---|---|---|
| Normal | Normal | 5,159 | 688 | 1,040 | 6,887 |
| Continuo | Rhonchi, Wheeze, Stridor | 506 | 124 | 305 | 935 |
| Discontinuo | Fine Crackle, Coarse Crackle | 961 | 189 | 83 | 1,233 |
| nula (`es_mixto`) | Wheeze+Crackle | 30 | 3 | 1 | 34 |
| **Total** | | **6,656** | **1,004** | **1,429** | **9,089** |

Las tres clases son una agrupación de este proyecto; la fuente publica los 7 tipos.

## Calidad conocida

1. **Intra comparte pacientes con train:** 162 de 162. Inter no comparte ninguno. Por eso intra es solo un resultado
   secundario, rotulado "pacientes ya vistos" (ADR-001, enmienda 1).
2. **Una copia exacta de audio** entre train e intra (paciente `41279835`), con anotaciones distintas. Se decidió excluir
   de la evaluación la copia de intra, `41279835_14.1_0_p1_2050` (ADR-001, enmienda 1). Lo implementa SPR-009; silver la
   conserva. Intra evaluable: 378 grabaciones y 1,002 eventos, antes de las exclusiones que fije G2.
3. **Pocos Discontinuo en inter:** 83 eventos de 13 pacientes; 2 pacientes aportan 52.
4. **Distribución distinta en inter:** Discontinuo es 5.8 % de los eventos (14.4 % en train) y Continuo 21.3 % (7.6 %).
5. **Transitorio al inicio de muchas grabaciones,** parecido entre pacientes distintos, probablemente del equipo.
6. **`indice_evento` no es orden temporal:** en 1,124 grabaciones el JSON no lista los eventos por hora de inicio. Para
   ordenar se usa `inicio_ms`.
7. **Faltantes:** ninguno en columnas requeridas. Las 187 grabaciones `Poor Quality` no tienen eventos anotados.

## Conciliación

| Magnitud | Este repositorio | Referencia | Resultado |
|---|---|---|---|
| Grabaciones | 2,683 (1,949 + 355 + 379) | 2,683 (`docs/solicitud.md`; README de BioCAS2022: 1,949 + 734) | Coincide |
| Pacientes | 292 (251 de train + 41 de inter) | 292 (`docs/solicitud.md`; `SPRSound_patient_summary.csv`) | Coincide |
| Frecuencia | 8,000 Hz en los 2,683 WAV | 8 kHz (`docs/solicitud.md`) | Coincide |

## Usos no adecuados

1. Presentar el resultado de intra como desempeño en pacientes no vistos, combinarlo con inter o usarlo para elegir
   variantes o modelos.
2. Diagnóstico o uso clínico.
3. Generalizar a adultos, a otros hospitales o a otros estetoscopios.
4. Tratar eventos o grabaciones como observaciones independientes en intervalos o pruebas estadísticas.
