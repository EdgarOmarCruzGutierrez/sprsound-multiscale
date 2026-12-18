# Solicitud del proyecto

## Qué se pide

Desarrollar y evaluar un método para clasificar sonidos respiratorios pediátricos (SPRSound) que extraiga y fusione características acústicas multiescala. El énfasis está en mejorar la identificación de los sonidos discontinuos (crepitantes). La validación debe ser independiente por paciente.

- **Pregunta:** ¿las características acústicas multiescala, diseñadas para representar fenómenos tonales y transitorios, mejoran la clasificación frente a las características espectrales y temporales convencionales (62 variables)?
- **Hipótesis:** las características temporales de corta duración, los coeficientes wavelet y la agregación estadística robusta representan mejor los transitorios de los crepitantes y mejoran su clasificación en pacientes no vistos.
- **Problema científico:** el bajo desempeño en la clase Discontinuo. Subir la exactitud global no basta.

Plan completo: `docs/antecedentes/plan_de_investigacion_comia.md` (solo en la copia local; está excluido de git).

## Para quién

Un artículo académico (COMIA). Edgar Omar Cruz Gutiérrez es el responsable de aprobar las puertas.

## Entregables

1. `COMIA_01_Baseline`: reproducción y corrección de la línea base.
   - Duración real del evento, calculada antes del relleno con ceros.
   - Último cuadro anclado al final del evento.
   - Ningún valor NaN ni infinito.
   - Pesos de XGBoost calculados solo con las etiquetas de entrenamiento de cada pliegue interno.
   - Particiones por paciente guardadas.
2. `COMIA_02_Multiscale`: cuadros de 4, 8, 16, 32, 64 y 128 ms con 50 % de traslape. En las escalas cortas se calculan RMS, amplitud máxima, curtosis, factor de cresta, tasa de cruces por cero, variación absoluta media y RMS de la primera diferencia. Se compara cada escala sola, y después las escalas concatenadas, contra las 62 variables originales usando Gradient Boosting.
3. Ramas adicionales de la propuesta (wavelet y agregación robusta) y el manuscrito.

**Fecha:** PENDIENTE.

## Resultados previos que deben conservarse como referencia

| Modelo | F1 macro CV anidada | F1 macro inter | F1 Discontinuo inter |
|---|---|---|---|
| Gradient Boosting | 78.0 % | 69.3 % | 39.5 % |
| XGBoost | 74.2 % | 63.9 % | 33.7 % |
| Regresión logística | 75.9 % | 61.6 % | 29.5 % |

El 78.9 % de la regresión logística con la regla de decisión ajustada se reporta aparte. No se compara con los resultados que usan la regla de decisión convencional.

## Criterios de aceptación

1. La validación es independiente por paciente: ningún paciente aparece a la vez en train y en la prueba inter y, en cada división de la CV anidada (externa o interna), ningún paciente está a la vez en entrenamiento y en validación. La prueba oficial intra comparte sus 162 pacientes con train por diseño de la fuente; se reporta solo como resultado secundario, rotulado "pacientes ya vistos" (ADR-001, enmienda 1, aprobada por el responsable el 2026-12-18).
2. Todos los experimentos usan las mismas particiones guardadas.
3. La métrica principal es el F1 de la clase Discontinuo en la prueba inter; el F1 macro es la métrica secundaria. Ambas se reportan con intervalo de confianza por bootstrap agrupado por paciente.
4. La prueba oficial (intra e inter) se usa una sola vez, al final.

## Datos

SPRSound (SJTU), github.com/SJTU-YONGFU-RESEARCH-GRP/SPRSound, licencia CC BY 4.0. Audio pediátrico público y anonimizado: 2,683 grabaciones de 292 pacientes a 8 kHz.

## Dudas abiertas

- Fecha de entrega y lineamientos de formato de COMIA.
- Si se mantienen las exclusiones de eventos mixtos y de grabaciones de mala calidad en los experimentos multiescala.
- Qué familia wavelet y qué niveles de descomposición se usarán.
