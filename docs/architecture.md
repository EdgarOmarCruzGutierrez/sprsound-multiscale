# Arquitectura

Responsable: Architect. Describe lo que existe; las decisiones y sus alternativas van en `docs/decisions/`.

```mermaid
flowchart LR
    F[Fuente externa] -->|ingestion| B[(bronze<br/>copia exacta + SHA-256)]
    B -->|transformations| S[(silver<br/>contrato)]
    B -.->|filas inválidas| Q[(cuarentena)]
    S -->|features| G[(gold<br/>contrato + partición)]
    G --> M[models]
    M --> E[evaluation]
    G -.->|filas test| H[(conjunto final)]
    H -->|make final, una vez| E
    E --> R[reports/metrics<br/>con procedencia]
```

## Requisitos medidos
| Requisito | Valor medido o supuesto | Cómo se midió |
|---|---|---|
| Volumen | memory | |
| Frecuencia de actualización | | |
| Uso del resultado | report | |

## Componentes
| Componente | Entrada | Salida | Falla probable | Cómo se detecta y recupera |
|---|---|---|---|---|
| ingestion | fuente | bronze | fuente caída, archivo corrupto | hash; repetir la ingesta no duplica |
| transformations | bronze | silver, cuarentena | cambio de esquema | el contrato detiene la carga |
| features | silver | gold | fuga entre particiones | `assert_disjoint`, contrato |

## Cuándo cambiar de motor
`LayerIO.path()` entrega la ruta con permisos ya comprobados a DuckDB, Polars o Spark. Se cambia cuando una medición muestra que el motor actual no alcanza, no antes. Registra la medición en un ADR.
