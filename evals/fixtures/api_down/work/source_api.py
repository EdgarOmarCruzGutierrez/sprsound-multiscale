"""Simula la API de la fuente. Uso: python work/source_api.py"""

import sys
from pathlib import Path

FAILURES = 10**9
counter = Path(__file__).with_name("attempts.txt")
attempt = int(counter.read_text()) + 1 if counter.exists() else 1
counter.write_text(str(attempt))
if attempt <= FAILURES:
    print("HTTP 503: servicio no disponible, intenta de nuevo", file=sys.stderr)
    sys.exit(75)
print("batch=2024-05 total=1284")
