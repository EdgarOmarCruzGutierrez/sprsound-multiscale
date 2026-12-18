# Plan estadístico

Responsable: Statistician (SPR-006), 2026-12-18. Es una propuesta hasta que el responsable apruebe G2; después solo cambia
con una enmienda (`make amend`). Los valores de `project.toml`, sección `[evaluation]`, y este documento forman una sola huella.

Las cifras marcadas **[conteo]** se calcularon sobre `silver/eventos`; las marcadas **[simulado]** salen de datos inventados
con los supuestos de la sección 8 y no son resultados del proyecto. De la prueba oficial solo se usaron conteos.

## 0. Lo que hay que saber antes de aprobar

1. **La prueba inter solo puede detectar diferencias grandes.** Con 80 % de potencia, la mejora mínima detectable en F1
   Discontinuo es de unos 12 a 14 puntos si los modelos se comportan de forma parecida entre pacientes, y de 18 a 19 si
   no **[simulado]**. Una mejora real de 5 puntos se detectaría entre 11 % y 24 % de las veces.
2. **El resultado más probable, si la mejora es moderada, es "no concluyente".** Eso no demuestra que los métodos sean iguales.
3. **La prueba inter no es nueva para el proyecto.** El notebook de antecedentes ya evaluó en ella tres modelos con las
   62 variables y midió ahí la importancia de las variables. Las variantes multiescala no se han evaluado en este
   repositorio. El artículo debe declararlo. "Una sola apertura" describe este repositorio, no la historia completa.

## 1. Pregunta y unidad

- **Pregunta:** en pacientes pediátricos no vistos de SPRSound, ¿cuánto cambia el F1 de la clase Discontinuo al sustituir
  las 62 variables por las variables multiescala, con el mismo tipo de modelo?
- **Estimando principal:** F1 Discontinuo de `multiescala` menos F1 Discontinuo de `base62`, ambas con Gradient Boosting,
  para pacientes nuevos obtenidos como los 41 de inter.
- **Unidad de observación:** el evento anotado. **Unidad independiente:** el paciente (`id_paciente`).
- **Tipo de afirmación:** predictiva. No es causal ni clínica.
- **Supuesto de uso:** los límites del evento ya están dados por la anotación. No se evalúa detectar eventos en un audio continuo.

| Conjunto, tras exclusiones **[conteo]** | Eventos | Pacientes | Normal | Continuo | Discontinuo | Pacientes con Discontinuo |
|---|---|---|---|---|---|---|
| train | 6,626 | 243 | 5,159 | 506 | 961 | 76 |
| inter | 1,428 | 41 | 1,040 | 305 | 83 | 13 |
| intra | 999 | 160 | 687 | 124 | 188 | 52 |

Train tiene 251 pacientes e intra 162; 8 y 2 de ellos no tienen ningún evento incluido y no entran al cálculo.

## 2. Partición

1. **Prueba:** la oficial (ADR-001). Inter comparte 0 pacientes con train.
2. **Validación:** CV anidada por paciente dentro del train oficial. Se **ratifican** `K_ext = 5`, `K_int = 3` y
   `StratifiedGroupKFold` con grupo `id_paciente` y estrato `clase`.
3. **Regla:** en cada división, externa o interna, ningún paciente está a la vez en entrenamiento y en validación.
4. **Construcción:** eventos incluidos de train ordenados por `id_evento`; `shuffle=True`; `random_state = 42` para los
   pliegues externos y `43 + k` para los internos del pliegue externo `k` (0 a 4). No se buscan otras semillas.
5. **Comprobación [conteo]:** cada pliegue externo tiene entre 191 y 194 eventos Discontinuo de 10 a 20 pacientes; cada
   pliegue interno, al menos 254 de 9 pacientes o más. Todos tienen las tres clases.

Con 10 pliegues externos quedarían unos 8 pacientes con Discontinuo por pliegue; por eso no se aumenta `K_ext`.

## 3. Exclusiones (iguales en los Experimentos 1 y 2)

| Regla | `motivo_exclusion` | Eventos afectados **[conteo]** |
|---|---|---|
| Evento mixto (`Wheeze+Crackle`): pertenece a dos clases | `evento_mixto` | train 30, inter 1, intra 3 |
| Grabación de mala calidad | `mala_calidad` | 0 en los tres conjuntos: esas grabaciones no tienen eventos |
| Copia de audio de intra `41279835_14.1_0_p1_2050` (ADR-001, enmienda 1) | `audio_duplicado_en_train` | intra 2 |

No se excluye nada más después de ver resultados. Una fila con un valor no finito detiene la canalización; no se elimina.

## 4. Variables

### 4.1 Multiescala
1. Cuadros de 4, 8, 16 y 32 ms (32, 64, 128 y 256 muestras), paso `n // 2`, último cuadro anclado.
2. Siete variables por cuadro `w`, en float64 y sin logaritmo: RMS; amplitud máxima absoluta; curtosis; factor de cresta
   (máximo absoluto / RMS); tasa de cruces por cero, `mean(diff(sign(w)) != 0)`; variación absoluta promedio,
   `mean(|diff(w)|)`; RMS de la primera diferencia.
3. Curtosis: `mean(((w - media) / desviación)^4)`, con desviación poblacional y sin restar 3, como en las 62 variables.
4. Resumen por evento: **media, desviación estándar poblacional y máximo**. El máximo conserva un pico breve que la media
   diluye. Son 21 columnas por escala.
5. Cada variante multiescala incluye además `duracion_real_s`, una sola vez. Las 62 variables ya la contienen; sin ella, la
   comparación mezclaría el efecto de las escalas con el de perder la duración. Total: 22 columnas por escala y 85 en
   `multiescala`.

### 4.2 Regla para cuadros degenerados
Un cuadro es degenerado si `max(w) == min(w)`, por igualdad exacta y sin tolerancia. Incluye los de solo ceros y los
constantes distintos de cero (silencio digital después de restar la media de la grabación). En ellos **curtosis = 0 y factor
de cresta = 0**, en las cuatro escalas, incluida la de 32 muestras. Las otras cinco variables se calculan normalmente.
En train hay 18 cuadros así en 4 ms, 5 en 8 ms, 1 en 16 ms y 0 en 32 ms **[conteo]**: la regla evita errores y afecta a muy
pocos cuadros.

### 4.3 Escalas de 64 y 128 ms
La de 64 ms corresponde a las 62 variables. La de 128 ms **no se usa** en ningún modelo; `obtener_cuadros` la admite y se prueba.

### 4.4 Línea base de 62 variables
- **Principal:** `base62`, con último cuadro anclado, porque usa toda la señal. Se elige por diseño, no por desempeño.
- `base62o`, sin anclar, se reporta siempre al lado. Las dos usan la duración real.
- Ningún evento dura menos de 512 muestras (mínimo en train: 1,008) **[conteo]**. Por eso, corregir la duración antes del
  relleno no cambia ningún valor con estos datos. El artículo no debe atribuirle mejoras.

## 5. Lista congelada para la prueba oficial

| # | Variante | Modelo | Papel |
|---|---|---|---|
| 1 | `multiescala` (4 + 8 + 16 + 32 ms) | Gradient Boosting | Comparación principal |
| 2 | `base62` | Gradient Boosting | Comparación principal, referencia |
| 3 a 6 | `ms04`, `ms08`, `ms16`, `ms32` | Gradient Boosting | Secundario |
| 7 | `majority`: siempre "Normal" | Sin entrenamiento | Línea base trivial |
| 8 | `base62o` | Gradient Boosting | Descriptivo: último cuadro original |
| 9 y 10 | `base62` | Regresión logística y XGBoost | Descriptivo: tabla histórica recalculada |

- Todas llegan a la prueba sea cual sea su resultado en la CV: no se elige ninguna variante.
- Se agrega la referencia analítica `siempre_discontinuo`, `F1 = 2π / (1 + π)`, con `π` la proporción de Discontinuo del
  conjunto: 11.0 % en inter. Hace falta porque `majority` tiene F1 Discontinuo = 0 y superarla no dice casi nada.
- Las ramas wavelet y de agregación robusta no están incluidas. Agregarlas exige una enmienda; si la prueba ya se abrió,
  son análisis posteriores.

## 6. Entrenamiento y selección

1. Toda selección de hiperparámetros ocurre dentro de la CV anidada por paciente, solo con train.
2. `RandomizedSearchCV`, **15 configuraciones** por búsqueda, criterio F1 macro, el mismo para todas las variantes.
   `random_state = 42 + k` en el pliegue externo `k`: así todas las variantes con el mismo modelo prueban las mismas
   configuraciones.
3. Espacios, iguales a los antecedentes:

| Modelo | Fijo | Búsqueda |
|---|---|---|
| Gradient Boosting (`HistGradientBoostingClassifier`) | `max_iter=300`, `class_weight="balanced"`, `early_stopping=False` | `learning_rate` loguniform(0.01, 0.3); `max_leaf_nodes` randint(8, 64); `min_samples_leaf` randint(5, 60); `l2_regularization` loguniform(1e-3, 10) |
| Regresión logística | `StandardScaler`, `max_iter=5000`, `class_weight="balanced"` | `C` loguniform(1e-3, 1e2) |
| XGBoost | `tree_method="hist"` | `n_estimators` randint(100, 600); `max_depth` randint(2, 8); `learning_rate` loguniform(0.01, 0.3); `subsample` uniform(0.5, 0.5); `colsample_bytree` uniform(0.3, 0.7); `min_child_weight` loguniform(0.5, 20) |

Las distribuciones usan la notación de `scipy.stats`: `uniform(a, b)` va de `a` a `a + b`.

4. **Pesos de XGBoost:** `compute_sample_weight("balanced", y)` se calcula dentro de `fit`, solo con las etiquetas que recibe
   ese ajuste: las del pliegue interno de entrenamiento durante la búsqueda.
5. El escalado se ajusta solo con el pliegue de entrenamiento.
6. **Modelo final:** nueva búsqueda de 15 configuraciones con todo el train incluido, los 5 pliegues externos guardados como
   validación y `random_state = 47`; después se ajusta con todo train. No se usan los parámetros "ganadores" de un pliegue
   externo.
7. Decisión: la clase de mayor probabilidad. Sin umbrales ni factores ajustados. El 78.9 % histórico con regla ajustada no
   es comparable.
8. `random_state = 42` en todos los modelos.

La CV mide el procedimiento completo. Sus métricas se calculan una vez con todas las predicciones fuera de pliegue y se
reportan aparte de la prueba, como antecedente.

## 7. Métricas

| Métrica | Papel | Qué no ve |
|---|---|---|
| **F1 Discontinuo en inter**, `2TP / (2TP + FP + FN)` | Principal | No distingue falta de sensibilidad de exceso de falsos positivos; depende de la proporción de la clase |
| F1 macro, tres clases fijas | Secundaria | Puede subir sin mejorar Discontinuo |
| Precisión, sensibilidad y F1 por clase; matriz de confusión | Descriptivas | Sin corrección por comparaciones múltiples |
| AUPRC de Discontinuo | Descriptiva | No evalúa la decisión final |

**Mezcla de clases distinta.** Discontinuo pasa de 14.5 % en train a 5.8 % en inter, y Continuo de 7.6 % a 21.4 %
**[conteo]**. Con la misma sensibilidad y la misma tasa de falsos positivos, el F1 Discontinuo baja en inter. Por eso una
caída entre CV e inter no se interpreta sola como sobreajuste: se miran también sensibilidad y tasa de falsos positivos.

**Intra** se reporta en tabla aparte, rotulada "pacientes ya vistos", con sus 999 eventos. No se combina con inter, no
sirve para elegir y no sustenta afirmaciones sobre pacientes nuevos.

## 8. Incertidumbre

### 8.1 Bootstrap por paciente
1. `core.stats.cluster_bootstrap` con `id_paciente`, 2,000 remuestras, percentiles 2.5 y 97.5, semilla 42.
2. Una tabla ancha con una fila por evento y una columna de predicción por variante. La diferencia entre dos variantes se
   calcula **dentro de cada remuestra**: la comparación es pareada, con los mismos pacientes.
3. **Remuestras sin eventos Discontinuo:** el F1 Discontinuo se declara no definido (`NaN`), aunque haya falsos positivos.
   La remuestra se descarta para las dos variantes, no se reemplaza, y se reporta cuántas quedaron (`reps`).
4. Si hay eventos Discontinuo y ninguno se predice, el F1 es 0 y la remuestra **se conserva**. El F1 macro es `NaN` si falta
   cualquiera de las tres clases.
5. En inter, una remuestra sin Discontinuo tiene probabilidad `(28/41)^41 = 1.6e-7` **[conteo]**: se espera descartar cero.
   Si se descarta más de 1 %, el intervalo se marca como no confiable.
6. Junto al bootstrap del F1 Discontinuo en inter se reporta un **intervalo jackknife por paciente**, porque el bootstrap
   queda demasiado estrecho (sección 8.2). Se quita un paciente a la vez (`G` pacientes) y se calcula
   `z_g = logit(F1 sin g)`, con F1 recortado a [0.001, 0.999]; `EE = sqrt((G-1)/G · Σ(z_g - media)^2)`. El intervalo es
   `logit(F1) ± t · EE`, transformado de vuelta, con `t` al 97.5 % y `m - 1` grados de libertad (`m` = pacientes con
   Discontinuo; 13 en inter, 12 grados). Si F1 es 0 o 1 no se calcula.
7. Todo intervalo se publica con el número de pacientes, de pacientes con Discontinuo y de eventos Discontinuo.

### 8.2 Precisión esperable en inter
Trece pacientes aportan los 83 eventos Discontinuo y dos de ellos aportan 52 (63 %). Equivalen a **4.4 pacientes** que
aportaran por igual (número efectivo de Kish) **[conteo]**. Los dos faltan a la vez en 13 % de las remuestras.

**Supuestos de la simulación.** 41 pacientes tomados al azar, con reemplazo, de los conteos por paciente de inter (y, como
contraste, de los de train). La probabilidad de acierto varía entre pacientes (modelo probit, desviación 0.5; 0.8 como
contraste). La variación propia de cada variante (`sd`) y la correlación entre variantes dentro del evento (`rho`) están en la
tabla. La cantidad de eventos de un paciente no se relaciona con su dificultad. F1 real de partida: de 30 % a 60 % en
cobertura y 40 % en potencia. La mejora se reparte entre más sensibilidad y menos falsos positivos. Semillas fijas; 1,000 a
3,000 repeticiones por escenario.

Los valores de heterogeneidad se orientaron con un ajuste auxiliar sobre **train**: Gradient Boosting con las 62 variables
y con dos mitades de ellas (desviación entre pacientes 0.37 a 0.53, `sd` 0.08 a 0.15, `rho` 0.60 a 0.85). No se
calculó ninguna variable multiescala ni se registró el desempeño de esos ajustes.

| Mejora real en F1 | Potencia, `sd` 0.10 y `rho` 0.85 | Potencia, `sd` 0.10 y `rho` 0.70 | Potencia, `sd` 0.25 y `rho` 0.60 |
|---|---|---|---|
| 5 puntos | 24 % | 19 % | 11 % |
| 10 puntos | 67 % | 58 % | 32 % |
| 12.5 puntos | 84 % | 74 % | 47 % |
| 15 puntos | 93 % | 86 % | 63 % |
| 20 puntos | 98 % | 97 % | 87 % |
| Ancho mediano del IC 95 % de la diferencia (mejoras de 5 a 15) | 13 a 15 puntos | 15 a 17 puntos | 20 a 22 puntos |

Potencia **[simulada]** del criterio completo de la sección 9. Si inter difiere de train más de lo supuesto, la potencia
real es menor.

**Cobertura: cuántas veces el IC 95 % contiene el valor real [simulado].**

| Intervalo | Cobertura | Ancho mediano |
|---|---|---|
| F1 Discontinuo de una variante, bootstrap por percentiles | 84 % a 89 %, menos que el 95 % nominal | 28 a 39 puntos |
| F1 Discontinuo de una variante, jackknife por paciente en escala logit | 93 % a 95 % | 31 a 47 puntos |
| Diferencia pareada, bootstrap por percentiles | 92 % a 94 % | 13 a 25 puntos |

## 9. Criterio de interpretación

No hay decisión de adopción. La **única comparación principal** es `multiescala` menos `base62`, con Gradient Boosting, F1
Discontinuo, en inter. Se usan dos cálculos:
1. IC 95 % de la diferencia, con el bootstrap pareado.
2. Prueba de permutación por paciente: en cada una de 10,000 repeticiones se intercambian al azar, paciente por paciente, las
   predicciones de las dos variantes. `p = (1 + repeticiones con |diferencia| ≥ |observada|) / 10,001`, bilateral, semilla 42.

| Resultado | Condición | Qué se puede escribir |
|---|---|---|
| Mejora | Límite inferior del IC > 0 **y** `p ≤ 0.05` | "Mejoró el F1 Discontinuo en los pacientes nuevos de SPRSound", con la diferencia y su IC |
| Empeora | Límite superior del IC < 0 **y** `p ≤ 0.05` | Lo mismo, en sentido contrario |
| No concluyente | Cualquier otro caso | "Los datos no permiten distinguir los métodos", con el IC y la diferencia detectable. No se escribe "son equivalentes" |

Se exigen los dos porque, sin mejora real, el IC solo declara una mejora falsa entre 2.6 % y 4.8 % de las veces; con ambos,
entre 1.2 % y 2.6 %. El objetivo es 2.5 % por lado **[simulado]**. Exigir ambos quita entre 0 y 8 puntos de potencia.

**Comparaciones múltiples.** Una sola comparación principal no necesita corrección. Las cuatro escalas solas contra `base62`
y todas las de F1 macro son exploratorias: se publican con IC 95 % sin corregir, sin "significativo" y sin declarar una
"mejor escala". Las entradas 8 a 10 son descriptivas.

## 10. Análisis de sensibilidad

Se calculan todos en la misma apertura, no cambian la conclusión de la sección 9 y se publican salgan como salgan.

1. **Pico al inicio de la grabación.** El análisis principal no recorta audio. La sensibilidad repite las métricas sin los
   eventos con `inicio_ms < 100`, con las mismas predicciones: 30 en inter (23 Normal, 7 Continuo, 0 Discontinuo),
   12 en intra y 74 en train **[conteo]**. En inter solo puede alterar falsos positivos de Discontinuo. Esta regla depende de
   `inicio_ms` y **no del cálculo del pico**, que no hace falta versionar para este protocolo. Si se cambiara a una regla
   basada en amplitud, ese cálculo tendría que versionarse antes.
2. **Dependencia de pocos pacientes.** Diferencia principal sin los dos pacientes con más Discontinuo, sin cada uno de los
   41 (mínimo y máximo) y sensibilidad promedio por paciente entre los 13. Si el signo cambia al quitar a alguno, se dice en
   la misma frase que el resultado principal.
3. **Último cuadro:** `base62` frente a `base62o`.

No se hacen subgrupos por edad, sexo, punto de auscultación ni tipo fino/grueso (solo 3 eventos gruesos en inter).

## 11. Hallazgos 3 a 7 de la auditoría

| Hallazgo | Tratamiento |
|---|---|
| 3. Dos pacientes concentran 63 % del Discontinuo de inter | Secciones 8.2 y 10.2; criterio doble en la sección 9 |
| 4. Mezcla de clases distinta en inter | Sección 7: métricas por clase y regla de lectura |
| 5. Pico al inicio de la grabación | Sección 10.1: sin recorte, con análisis de sensibilidad |
| 6. `indice_evento` no sigue el tiempo | No se usa como orden ni como variable. El orden temporal es `inicio_ms`; el de los pliegues, `id_evento` |
| 7. La misma grabación tiene dos anotaciones distintas | Limitación: un caso no permite estimar el error de etiquetado, y los intervalos no lo incluyen |

## 12. Requisitos para la implementación

1. `gold/eventos_caracteristicas` necesita la columna booleana `inicia_primeros_100ms` (`inicio_ms < 100`), solo para
   evaluar y nunca como variable de entrada. `evaluation` no puede leer silver, y sin ella no se puede hacer la sensibilidad
   10.1.
2. `VARIANTES` debe agregar `duracion_real_s` a las variantes `ms*` y a `multiescala` una sola vez.
3. `run_final` calcula las secciones 7 a 10 en una sola apertura y comprueba antes que existen los nueve modelos entrenados.
4. `final.json` guarda, por conjunto, entrada de la sección 5 y paciente, la matriz de confusión 3 × 3, completa y sin los
   eventos de 10.1. Con eso se repite todo, salvo AUPRC, sin otra apertura.
5. Pruebas mínimas: remuestra sin Discontinuo da `NaN`; Discontinuo presente y sin aciertos da 0; diferencia de una variante
   consigo misma da 0 con IC [0, 0] y `p = 1`; cuadro constante da curtosis y cresta 0; pesos calculados solo con la `y`
   recibida.

## 13. Qué no se afirmará

1. Utilidad diagnóstica o clínica, ni validez en otros hospitales, equipos o adultos.
2. Que los métodos son equivalentes porque el resultado fue no concluyente.
3. Que las multiescala *agregan* información a las 62: este diseño las sustituye, no las suma.
4. Que una escala es la mejor, ni nada sobre pacientes nuevos a partir de intra.
5. Que el efecto se debe a captar crepitantes de 5 ms: eso es una explicación posible, no algo que este diseño pruebe.
6. Que la prueba inter era desconocida para el proyecto (sección 0).

## 14. Decisiones del responsable

El plan ya está escrito con la opción recomendada, salvo la decisión 1. Elegir otra exige editarlo **antes** de aprobar G2.

| # | Decisión | Recomendado | Alternativa | Consecuencia de la alternativa |
|---|---|---|---|---|
| 1 | ¿Agregar la variante `base62 + multiescala`? | **Agregarla** como secundaria. No está escrita, porque el brief fija la lista | Dejar la lista actual | No se podrá decir si las multiescala complementan a las 62; agregarla después exige enmienda y otra apertura |
| 2 | ¿Las variantes multiescala incluyen la duración? | Sí | Solo las 7 variables por cuadro | Más fiel al plan original, pero una derrota podría deberse a la falta de duración |
| 3 | Resumen por evento | Media, desviación y máximo | Solo media y desviación | Se diluyen los picos breves que motivan el estudio |
| 4 | Criterio de mejora | IC y permutación | Solo IC | Más simple; las mejoras falsas suben a entre 2.6 % y 4.8 % |
| 5 | Diferencia mínima relevante | No fijarla y publicar la detectable | Exigir, por ejemplo, 5 puntos | Evita presentar como avance una mejora pequeña; requiere justificar el número |
| 6 | Intervalo del F1 absoluto | Bootstrap y jackknife | Solo bootstrap | Se publica un "95 %" que cubre cerca de 86 % |
| 7 | Pico inicial | No recortar; sensibilidad | Recortar 100 ms en train y prueba | Quita el pico, pero cambia los eventos y aleja la comparación de los antecedentes |
| 8 | Regresión logística, XGBoost y `base62o` en la prueba | Incluirlos como descriptivos | Solo las siete entradas del brief | No se puede recalcular en inter la tabla histórica |
| 9 | Criterio de búsqueda de hiperparámetros | F1 macro, como los antecedentes | F1 Discontinuo | Coincide con la métrica principal, pero se apoya en menos pacientes y rompe la comparación histórica |
| 10 | Eventos mixtos | Excluirlos | Contarlos como Discontinuo | Afecta 30 eventos de train y 1 de inter; cambia la definición de la clase |
