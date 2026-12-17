# Reproducibilidad

Responsable: MLOps.

```bash
make setup      # .venv con versiones exactas (uv.lock o requirements.lock)
make check      # los mismos controles que CI
make pipeline   # bronze -> silver -> gold -> modelo -> validación
```

- **Datos:** no se versionan. `data/manifests/bronze.json` guarda el hash de cada archivo original: si vuelves a descargar la fuente y el hash cambia, no es la misma versión.
- **Resultados:** cada archivo de `reports/metrics/` incluye commit, hash de datos y protocolo, comando, semilla y versiones.
- **Límite conocido:** la semilla fija no garantiza resultados idénticos bit a bit entre procesadores o versiones de bibliotecas.
