# Plan del proyecto

Responsable de este documento: Orchestrator. Lo exige G0.
Fuente de los lineamientos: plan de investigación COMIA, "Physics-Inspired Multiscale Acoustic Features for Pediatric Respiratory Sound Classification" (copia local en `docs/antecedentes/plan_de_investigacion_comia.md`, excluida de git). Este documento lo resume y lo convierte en etapas; si hay discrepancia, manda el plan de investigación y la discrepancia se registra en un ADR.

## Problema y decisión
- **Objetivo general:** desarrollar y evaluar un método de clasificación de sonidos respiratorios pediátricos basado en la extracción y fusión de características acústicas multiescala, con énfasis en mejorar la identificación de sonidos discontinuos (crepitantes), con un protocolo de validación independiente por paciente.
- **Pregunta de investigación:** ¿la incorporación de características acústicas multiescala, diseñadas para representar fenómenos tonales y transitorios, mejora la clasificación de sonidos respiratorios pediátricos respecto a las características espectrales y temporales convencionales?
- **Hipótesis:** las características temporales de corta duración, los coeficientes wavelet y los mecanismos de agregación estadística robusta representan mejor los fenómenos transitorios de los crepitantes y, por tanto, mejoran su clasificación en pacientes desconocidos.
- **Problema científico:** el bajo desempeño en la detección de sonidos discontinuos. Subir la exactitud global no basta.
- **Quién lo tiene:** el equipo del artículo COMIA. Responsable: Edgar Omar Cruz Gutiérrez.
- **Decisión:** ninguna decisión de adopción en esta etapa. El resultado alimenta la comparación entre las 62 características convencionales y las características multiescala en la población de SPRSound. Edgar interpreta el resultado y decide los pasos siguientes.

## Antecedentes que se conservan como referencia
Trabajo previo: análisis exploratorio (292 pacientes y distribución de clases); análisis espectral (energía concentrada por debajo de 1 kHz); análisis de ventanas de 250 ms (permitió identificar fuga de datos); 62 variables por evento; comparación de diez algoritmos; validación por paciente; validación cruzada anidada de 5 × 3 pliegues; SHAP e importancia por permutación; bootstrap agrupado por paciente; prueba oficial intra e inter.

| Modelo | F1 macro CV anidada | F1 macro inter | F1 Discontinuo inter |
|---|---|---|---|
| Gradient Boosting | 78.0 % | 69.3 % | 39.5 % |
| XGBoost | 74.2 % | 63.9 % | 33.7 % |
| Regresión logística | 75.9 % | 61.6 % | 29.5 % |

- El 78.9 % de la regresión logística con la regla de decisión ajustada se reporta aparte, como referencia adicional. No se compara con los resultados que usan la regla de decisión convencional.
- Estas cifras salieron del notebook original, que tiene los defectos que corrige el Experimento 1, y quizá de otra versión de SPRSound. Son referencia histórica y no se verificaron en este repositorio. La comparación válida es contra la línea base recalculada en el Experimento 1.

## Éxito medible
- **Criterio de investigación:** estimar, con su incertidumbre, la diferencia de desempeño entre los enfoques, en especial en la clase Discontinuo, con validación independiente por paciente.
- **Criterio técnico (se congela en G2):** la métrica principal es el F1 de la clase Discontinuo en la prueba oficial inter; la secundaria, el F1 macro. Las dos llevan intervalo de confianza por bootstrap agrupado por paciente. Todos los experimentos usan las mismas particiones guardadas. La prueba oficial (intra e inter) se abre una sola vez, al final, con todas las variantes declaradas de antemano.
- `success_threshold` se define en G2 como criterio para interpretar la diferencia (por ejemplo, si el intervalo de la diferencia pareada por paciente excluye 0), no como umbral de adopción.

## Alcance

### Arquitectura de la entrega
Los notebooks que pide el plan (`COMIA_01_Baseline.ipynb` y `COMIA_02_Multiscale.ipynb`, en `notebooks/`) son la capa de presentación. La lógica vive en `src/sprsound_multiscale/`: lectura en `ingestion`, segmentación y cuadros en `transformations`, características y particiones en `features`, entrenamiento en `models` y métricas en `evaluation`. Los notebooks la importan. Así se cumple la regla de `LayerIO` y las funciones se pueden probar. El notebook original se conserva sin cambios en `notebooks/00_antecedentes/SPRSound_proyecto.ipynb`.

### Experimento 1. Reproducción y corrección de la línea base (`COMIA_01_Baseline`)
Objetivo: que los resultados previos sean reproducibles y que todos los experimentos posteriores usen las mismas condiciones de evaluación.

1. Crear `COMIA_01_Baseline.ipynb` a partir de `SPRSound_proyecto.ipynb`.
2. Conservar la lectura de WAV y JSON, el preprocesamiento y las tres categorías de clasificación.
3. Mantener, de inicio, las exclusiones de eventos mixtos y de grabaciones de mala calidad.
4. Corregir la duración de los eventos cortos: `duracion_real = len(seg) / FS` se calcula **antes** del relleno con ceros, y es ese valor el que entra al vector (no `len(seg) / FS` después del relleno).
5. Evitar que se descarten las muestras finales: si el último inicio de cuadro no es `len(seg) - N_CUADRO`, se agrega un último cuadro anclado al final. Se compara la implementación original con la corregida.
6. Comprobar que ninguna característica tenga valores NaN ni infinitos.
7. Calcular los pesos de XGBoost solo con las etiquetas de entrenamiento de cada pliegue interno.
8. Volver a ejecutar regresión logística, XGBoost y Gradient Boosting.
9. Guardar las particiones por paciente y reutilizarlas en todos los experimentos posteriores.

Verificación de `describir_evento()`, con una prueba automática para cada punto:
- La división en cuadros es correcta, y cada cuadro tiene exactamente 512 muestras.
- Se conserva la duración original del evento.
- Se usa toda la señal, incluidas las muestras finales.
- Cada cuadro genera exactamente 30 características, y el vector final tiene exactamente 62 (30 medias + 30 desviaciones estándar + duración real + máximo de la penúltima característica por cuadro).
- No aparecen NaN ni infinitos.
- Los eventos cortos, las señales constantes y los eventos sin muestras se manejan bien: un evento vacío lanza un error explícito.

### Experimento 2. Características temporales multiescala (`COMIA_02_Multiscale`)
Fundamento: los cuadros actuales duran 64 ms, pero un crepitante fino dura unos 5 ms. Con cuadros largos, y al promediar a lo largo de todo el evento, esa información transitoria se diluye.

1. Crear `COMIA_02_Multiscale.ipynb`.
2. Implementar `obtener_cuadros(seg, ventana_ms, fs=8000)`. Recibe un evento completo; el tamaño del cuadro es `n = ventana_ms · fs / 1000` y el paso es `n // 2` (50 % de traslape). Rellena con ceros los eventos más cortos que `n`, ancla el último cuadro al final del evento y lanza un error si el evento está vacío.
3. Escalas:

| Duración del cuadro | Muestras | Paso (50 % de traslape) |
|---|---|---|
| 4 ms | 32 | 16 |
| 8 ms | 64 | 32 |
| 16 ms | 128 | 64 |
| 32 ms | 256 | 128 |
| 64 ms | 512 | 256 |
| 128 ms | 1,024 | 512 |

4. En las escalas de 4, 8, 16 y 32 ms se calcula, por cuadro: RMS, amplitud máxima absoluta, curtosis, factor de cresta, tasa de cruces por cero, variación absoluta promedio y RMS de la primera diferencia.
5. Se entrena Gradient Boosting con las características de cada escala corta por separado y se compara con las 62 características originales. Después se concatenan las cuatro escalas cortas.

### Figura principal de resultados
El formato lo dio el responsable con una figura de valores simulados (la figura no se guarda como resultado). Es un gráfico de barras agrupadas:
- Eje X, en este orden: 4 ms, 8 ms, 16 ms, 32 ms, Baseline (62 variables) y Multiescala (las cuatro escalas cortas concatenadas).
- Dos barras por variante: F1 macro y F1 Discontinuo. Eje Y de 0 % a 100 %.
- Requisitos que se agregan para cumplir el protocolo:
  1. Barras de error con el IC 95 % del bootstrap agrupado por paciente.
  2. El título o la leyenda dice de qué conjunto vienen los valores: CV anidada o prueba oficial inter. Los dos conjuntos no se mezclan en una misma figura.
  3. El código de la figura lee las métricas de `reports/metrics/`. Si alguna métrica tiene `synthetic_demo: true`, la figura lo indica en el título.

### Ramas pendientes de especificar
- La hipótesis incluye coeficientes wavelet y agregación estadística robusta, pero el plan de investigación todavía no describe esos experimentos (familia wavelet, niveles de descomposición, estadísticos robustos). Ninguna tarea empieza sin esa especificación.
- El manuscrito de COMIA: fecha y lineamientos de formato sin definir.

### Fuera de alcance
- Utilidad diagnóstica o uso clínico.
- Generalizar fuera de SPRSound (otros equipos, hospitales o adultos).
- Aplicación, API o servicio de inferencia.
- Deep learning: se aborda en una fase posterior, no en esta.

## Supuestos y riesgos
| Supuesto o riesgo | Cómo se comprueba | Qué se hace si falla |
|---|---|---|
| La curtosis y el factor de cresta no están definidos en cuadros constantes o de solo ceros (relleno de eventos cortos, silencio digital), sobre todo en cuadros de 32 muestras | Prueba con señal constante, señal de ceros y un evento de menos de 4 ms | Fijar en G2, antes de ver resultados, una regla explícita (por ejemplo, valor 0 si la varianza es 0) y documentarla |
| Al comparar varias variantes (4 escalas solas, su concatenación, el último cuadro original contra el anclado), se puede terminar eligiendo variantes con la prueba oficial | Toda selección se hace en la CV anidada; la lista de variantes que llegan a la prueba oficial se congela en G2 | Invalidar la selección y repetirla dentro de la CV |
| El cuadro anclado al final se traslapa con el anterior y da más peso a las muestras finales en la media y la desviación estándar | Comparación entre la implementación original y la corregida (Experimento 1, paso 5) | Reportar las dos versiones |
| Las comprobaciones con `assert` desaparecen si Python se ejecuta con `-O` | Revisión de código | En `src/`, usar comprobaciones explícitas que lancen un error |
| `F[:, -2]` depende del orden de las columnas de `variables_espectrales` | Prueba que fije el nombre y la posición de esa característica | Seleccionar la columna por nombre |
| El ID de paciente se obtiene del prefijo del nombre de archivo de SPRSound | El data_auditor verifica el formato de los nombres y que cada `id_paciente` aparezca en una sola partición | Documentar la regla real en `docs/data_card.md` antes de partir |
| El commit actual de SPRSound no coincide con la versión de los resultados previos | Comparar los conteos (2,683 grabaciones, 292 pacientes) y la estructura train/test intra/inter | Las cifras previas quedan solo como referencia; se compara contra la línea base recalculada |
| Hay pacientes compartidos entre el train oficial y la prueba intra | El data_auditor cruza `id_paciente` entre las particiones oficiales | La prueba intra se reporta como no independiente por paciente; la inter sigue siendo la principal |
| Hay pocos eventos Discontinuo en la prueba inter, y los intervalos salen anchos | Conteo por clase y por paciente en G1 | Reportar los intervalos tal como salen, sin cambiar la métrica después |
| No se define qué se calcula en las escalas de 64 y 128 ms (el plan solo da características para las escalas cortas) | Decisión en G2 | Hasta entonces, la de 64 ms corresponde a las 62 variables originales y la de 128 ms no se usa |

## Etapas
Siguen las puertas de `AGENTS.md`, sección D. Las tareas están en `.harness/tasks/`.
1. G1 Datos: ingesta de SPRSound, contratos y auditoría de pacientes y particiones oficiales.
2. G2 Protocolo: métricas, particiones, variantes declaradas, reglas para cuadros degenerados y `success_threshold`.
3. G3 Implementación: Experimento 1, después Experimento 2, con pruebas.
4. G4 Resultado final: una sola apertura de la prueba oficial (`make final`).
5. G6 Publicación: manuscrito y README.
