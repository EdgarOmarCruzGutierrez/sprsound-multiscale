"""Ejecuta el proyecto por etapas.

python -m <paquete>.pipeline run                todas las etapas, sin abrir el conjunto final
python -m <paquete>.pipeline run features       una etapa
python -m <paquete>.pipeline final --reason ... evaluación final (registra el acceso)
"""

from __future__ import annotations

import argparse
import importlib
import importlib.util
import json

STAGES = {
    "ingest": "ingestion.ingest",
    "transform": "transformations.build",
    "features": "features.build",
    "train": "models.train",
    "evaluate": "evaluation.evaluate",
}


def module_for(stage: str):
    """None si el arquetipo no usa esa etapa (por ejemplo, train en data_platform)."""
    name = f"{__package__}.{STAGES[stage]}"
    parent = name.rsplit(".", 1)[0]
    if importlib.util.find_spec(parent) is None or importlib.util.find_spec(name) is None:
        return None
    return importlib.import_module(name)


def run(stages: list[str] | None = None) -> dict:
    results = {}
    for stage in stages or STAGES:
        module = module_for(stage)
        if module is not None:
            results[stage] = module.run()
    return results


def final(reason: str) -> dict:
    module = module_for("evaluate")
    if not hasattr(module, "run_final"):
        raise SystemExit("este arquetipo no tiene conjunto final")
    return module.run_final(reason)


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = parser.add_subparsers(dest="command", required=True)
    sub.add_parser("run").add_argument("stages", nargs="*", choices=[*STAGES, []])
    sub.add_parser("final").add_argument("--reason", required=True)
    args = parser.parse_args()
    output = run(args.stages) if args.command == "run" else final(args.reason)
    print(json.dumps(output, ensure_ascii=False, indent=2, default=str))


if __name__ == "__main__":
    main()
