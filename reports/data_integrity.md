# Integridad de datos: SPRSound BioCAS2022 (SPR-005)

Data Integrity Auditor, 2026-12-18. Código base: commit `f0d1c58`.

## Decisión vigente: PASS, con condiciones (segunda vuelta, 2026-12-18)

Los dos hallazgos high quedaron decididos por escrito en ADR-001, enmienda 1. El texto la atribuye al responsable.

| Hallazgo high | Qué fija la enmienda | Estado |
|---|---|---|
| Intra comparte sus 162 pacientes con train | Intra es un resultado secundario, rotulado "pacientes ya vistos"; no se combina con inter ni sirve para elegir. La métrica principal se calcula solo en inter | Aceptado por el responsable. Los pacientes **siguen** compartidos: cambia lo que se puede afirmar, no los datos |
| Copia exacta de audio entre intra y train | La copia de intra lleva `incluido = False` y `motivo_exclusion = "audio_duplicado_en_train"` | Decidido, **sin implementar**: gold no existe y el código corresponde a SPR-009 |

**Contradicciones entre documentos:** ninguna que impida cerrar G1. `docs/solicitud.md` (criterio 1) ya coincide con la
enmienda; `docs/project_plan.md` (línea 105) y `docs/architecture.md` (4.4 y 5) son compatibles; `project.toml` no fija
el papel de intra.

**Efecto de la exclusión en intra:** de 379 a 378 grabaciones, de 1,004 a 1,002 eventos y de 189 a 188 Discontinuo. Se
mantienen los 162 pacientes y los 52 con Discontinuo. Inter y train no cambian.

**Recálculo:** se repitió la auditoría completa y su resultado es idéntico byte a byte al de la primera vuelta.

### Condiciones para las tareas siguientes

1. **Dónde probar la exclusión (medium).** SPR-009 pide comprobarla en gold, pero esos eventos quedan en el conjunto
   final, que SPR-009 y SPR-012 no pueden leer. La prueba debe hacerse sobre la función de `features`, con datos
   inventados y antes de escribir. SPR-014 confirma, tras la apertura única, 1,002 eventos de intra menos los que
   excluya G2.
2. **Redacción de los pliegues (low).** El criterio 1 de la solicitud dice que ningún paciente aparece "en más de un
   pliegue de validación de la CV". En una CV anidada, un paciente sí valida en un pliegue externo y también en pliegues
   internos. La regla correcta es: en cada división, interna o externa, ningún paciente está a la vez en entrenamiento y
   en validación. SPR-006 debe fijarla así.
3. **Contexto de SPR-014 (low).** Dice que intra "puede no ser independiente"; está confirmado que no lo es.
4. Los hallazgos 3 a 7 de la sección 7 siguen abiertos. SPR-006 ya tiene este reporte entre sus entradas.

## Historial: primera vuelta, BLOCKED (2026-12-18)

Texto original del primer bloqueo, `.harness/handoffs/SPR-005-data_auditor-1.json`. La línea 42 de la solicitud que cita
es la anterior a la enmienda.

Los datos son íntegros y train frente a inter está limpio. El bloqueo se debe solo a la prueba **intra**:

1. Sus 162 pacientes están todos en el train oficial.
2. Una de sus grabaciones es una copia exacta de una grabación de train. ADR-001 no contempla este caso.

La regla de este rol es `BLOCKED` ante entidades compartidas entre particiones. ADR-001 (aceptada, según su texto, por el
responsable) ya reconoce el punto 1, pero marca intra como `split = "test"`, y `docs/solicitud.md` (línea 42) pide que
ningún paciente aparezca en más de una partición. Ese conflicto lo resuelve la persona, no el auditor.

**Para levantarlo** hace falta una decisión escrita sobre dos puntos:

1. **Uso de intra.** Recomendación: conservarla como resultado secundario rotulado "pacientes ya vistos", fuera de la
   métrica principal y de toda afirmación sobre pacientes nuevos, y corregir la línea 42 de la solicitud.
2. **La copia exacta.** Recomendación: excluir de la evaluación la copia de intra (`41279835_14.1_0_p1_2050`, 2 eventos)
   con `incluido = False` y su motivo, en `features`. Bronze, silver y el train oficial no se tocan.

Después, este rol repite la comprobación y emite un handoff nuevo.

## 1. Identidad y procedencia

| Elemento | Observado |
|---|---|
| Archivos en bronze | 5,369; SHA-256 recalculado: 0 diferencias con `data/manifests/bronze.json` |
| Commit de origen | Uno: `bca1e51422a42a042441010081519610ef3845d0` |
| Licencia | CC BY 4.0 en todos los registros y en el archivo `LICENSE` |
| Datos sintéticos | 0 |
| Silver | SHA-256 de `grabaciones` (`4463a2720f1b`) y `eventos` (`5b876906d40d`) iguales a `tables.json` |

## 2. Alcance y método

Se leyeron los 2,683 WAV y 2,683 JSON de bronze con `wave` y `json` de la biblioteca estándar, sin usar el código de
`transformations`, y el resultado se comparó con silver. No se modificó ninguna capa. `data/03_gold/_holdout` no existe y
no se abrió nada de gold. De la prueba solo se calcularon conteos, como pide el brief.

Los scripts de auditoría quedaron fuera del repositorio. Lo que se puede repetir con `make contracts` está en
`tests/contracts/test_integridad_sprsound.py`.

## 3. Conteos

| Partición | Grabaciones | Pacientes | Eventos | Normal | Continuo | Discontinuo | Mixto |
|---|---|---|---|---|---|---|---|
| train | 1,949 | 251 | 6,656 | 5,159 | 506 | 961 | 30 |
| intra | 379 | 162 | 1,004 | 688 | 124 | 189 | 3 |
| inter | 355 | 41 | 1,429 | 1,040 | 305 | 83 | 1 |
| **Total** | **2,683** | **292** | **9,089** | **6,887** | **935** | **1,233** | **34** |

Los pacientes no se suman entre filas, porque los 162 de intra ya están en train: 251 + 41 = 292. Las 2,683 grabaciones y
los 292 pacientes coinciden con la referencia, sin diferencias por explicar.

Pacientes con al menos un evento de cada clase:

| Partición | Normal | Continuo | Discontinuo | Mixto |
|---|---|---|---|---|
| train | 235 | 56 | 76 | 9 |
| intra | 137 | 34 | 52 | 3 |
| inter | 39 | 13 | 13 | 1 |

**Discontinuo en inter:** 83 eventos (80 Fine Crackle, 3 Coarse Crackle), en 40 grabaciones de 13 pacientes. Eventos por
paciente: 32, 20, 7, 7, 4, 4, 2, 2, 1, 1, 1, 1, 1.

## 4. Regla de `id_paciente`

Verificada. `id_paciente` es el primer campo de `paciente_edad_género_punto_número`:

1. Los 2,683 nombres cumplen el patrón del README y dan 292 IDs únicos de 8 dígitos.
2. Segunda fuente: los 292 IDs son exactamente los de `Patient Summary/SPRSound_patient_summary.csv` del mismo commit. El
   género coincide en los 292 y la edad cae en el rango de sus grabaciones en los 292.
3. En silver, el ID es igual al recalculado en las 2,683 grabaciones y los 9,089 eventos.

Ejemplos de nombres: `docs/data_card.md`.

## 5. Evaluación de fuga

| Cruce | Pacientes compartidos |
|---|---|
| train ∩ inter | **0** |
| intra ∩ inter | **0** |
| train ∩ intra | **162 de 162** |

| Comprobación de audio | Resultado |
|---|---|
| Copia exacta (SHA-256 de las muestras) | 1 par: `41279835_14.1_0_p1_2050` (intra) y `41279835_14.1_0_p1_2945` (train), mismo paciente |
| Fragmentos idénticos en cualquier posición (huellas de 64 muestras) | 2 pares: el anterior y uno de train entre los pacientes `41097986` y `41267028`, con 204 muestras iguales (25.5 ms) al inicio |
| Correlación > 0.95 entre grabaciones de igual longitud (2,127,982 pares) | 2 pares: la copia exacta y uno de train entre pacientes distintos (0.952), parecido solo en el primer sexto |
| Pares que involucran a inter | 0 en las tres comprobaciones |

Los dos pares entre pacientes distintos se parecen solo al inicio de la grabación; después la correlación es
prácticamente cero. Es un transitorio de arranque, probablemente del equipo, y no audio de un paciente copiado en otro.

Todavía no hay características, imputación ni modelos: esa parte de la fuga se audita cuando exista gold (SPR-009,
SPR-012).

## 6. Anotaciones

1. Archivos ilegibles, WAV sin JSON o JSON sin WAV: 0.
2. Formato: los 2,683 WAV son mono, 16 bits, 8,000 Hz. Las etiquetas están dentro de los dominios del README.
3. Eventos con fin ≤ inicio, fuera de la grabación o solapados: 0.
4. Las 187 grabaciones sin eventos son exactamente las `Poor Quality` (train 177, intra 2, inter 8).
5. La etiqueta de grabación coincide con la que se deduce de sus eventos en 2,496 de 2,496. Es coherencia interna; no
   demuestra que las etiquetas sean correctas.

## 7. Hallazgos

| # | Severidad | Hallazgo | Impacto | Acción propuesta |
|---|---|---|---|---|
| 1 | high | 162 de 162 pacientes de intra están en train | Intra sobrestima el desempeño en pacientes nuevos | Decidido en ADR-001, enmienda 1 |
| 2 | high | Copia exacta de audio entre intra y train | El modelo se evaluaría con una grabación de su entrenamiento | Excluir la copia de intra en `features`: decidido, se implementa en SPR-009 |
| 3 | medium | Discontinuo en inter: 13 pacientes, y 2 aportan 52 de 83 eventos (63 %) | El F1 principal depende mucho de 2 pacientes; se espera un intervalo ancho con bootstrap por paciente | SPR-006 lo considera al fijar incertidumbre y criterio de éxito, sin usar otros datos de inter |
| 4 | medium | Inter tiene otra mezcla de clases: Discontinuo 5.8 % frente a 14.4 % en train; Continuo 21.3 % frente a 7.6 % | La CV en train no anticipa bien el resultado en inter | Reportar métricas por clase y declarar el cambio |
| 5 | medium | Transitorio inicial: amplitud > 5,000 en los primeros 100 ms en 53.6 % de train, 56.5 % de intra y 37.2 % de inter. 117 eventos inician en esos 100 ms, 39 de ellos en esas grabaciones | Un pico breve puede parecerse a un crepitante, justo lo que miden las escalas cortas | SPR-006 decide si se recorta o se hace un análisis de sensibilidad |
| 6 | low | `indice_evento` no sigue el tiempo en 1,124 grabaciones | Error si se usa como orden | Ordenar por `inicio_ms` |
| 7 | low | La copia exacta tiene anotaciones distintas: 1 evento Fine Crackle (2,676 a 7,323 ms) en una; Fine Crackle (4,083 a 6,171 ms) más Normal en la otra | Un caso de variación en la anotación; no permite estimar su frecuencia | Declararlo como limitación |

## 8. Recálculo de `reports/pipeline_quality.md`

**Confirmado sin correcciones:** filas y cuarentena (sección 1), conciliación (2), particiones, pacientes y eventos (3),
eventos por tipo y banderas (4) y rangos (5). El máximo de `n_muestras`, escrito `5.722e+04`, es exactamente 57,216.

Silver frente al recálculo: 0 diferencias en 10 campos de `grabaciones` y 7 de `eventos`, con llaves únicas y 0 eventos
huérfanos. No se recalcularon el tiempo, la memoria ni el tamaño en disco (sección 6), ni el contenido de `senal`, que el
revisor de SPR-004 comprobó en 103 eventos.

## 9. Comprobaciones no disponibles

1. Copias recodificadas, remuestreadas o con otro volumen y además desplazadas: el método no las detecta. Dos
   grabaciones no generaron huellas por baja actividad.
2. Una misma persona con dos IDs distintos: no se puede comprobar con datos anonimizados.
3. Quién anotó, el acuerdo entre anotadores y el periodo de recolección: no aparecen en los README de bronze.

## 10. Controles

**Primera vuelta:** `make contracts`, código 0 (`13 passed, 1 skipped`). `make gate-check G=G1`, código 2:

```text
G1 Datos:
  - data_auditor entregó BLOCKED para G1
  - data_auditor mantiene BLOCKED en SPR-005: nadie más puede levantarlo
```

**Segunda vuelta:**

| Comando | Código de salida | Salida |
|---|---|---|
| `make contracts` | 0 | `13 passed, 1 skipped` |
| `make gate-check G=G1` | 0 | `G1 Datos: OK` |
| `make check` | 0 | `191 passed, 1 skipped`; validate, lint, tareas, handoffs y evals selftest en OK |

La prueba omitida es el contrato gold de la demo, cuya tabla no existe. `gate-check` revisa la puerta, no la aprueba.
