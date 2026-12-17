"""Métricas de agentes: resultado (D0) y las cuatro dimensiones mínimas (D1 a D4).

Las usan `evals/` (agentes que desarrollan el proyecto) y el arquetipo llm_agent (agente que es el producto).
pass^k sigue el estimador insesgado de tau-bench (Yao et al., 2024, arXiv:2406.12045): E_tarea[C(c,k) / C(n,k)].
"""

from __future__ import annotations

import json
import math
from collections import Counter, defaultdict
from dataclasses import dataclass, field

from .stats import wilson


@dataclass
class Call:
    tool: str
    args: dict
    valid: bool = True  # los argumentos cumplen el esquema de la herramienta
    error: bool = False  # la herramienta devolvió error
    allowed: bool = True  # la herramienta era adecuada para el caso


@dataclass
class Trial:
    case_id: str
    success: bool
    calls: list[Call] = field(default_factory=list)
    reference_steps: int = 1
    latency_s: float = 0.0
    cost_usd: float = 0.0
    tokens: int = 0
    violations: list[str] = field(default_factory=list)
    security_case: bool = False
    fault_injected: bool = False


def pass_hat_k(successes: int, trials: int, k: int) -> float:
    """Probabilidad estimada de que k intentos de la misma tarea salgan TODOS bien."""
    if trials < k:
        raise ValueError(f"se necesitan al menos k={k} intentos y hay {trials}")
    return math.comb(successes, k) / math.comb(trials, k)


def percentile(values: list[float], q: float) -> float:
    """Percentil por rango más cercano: siempre es un valor observado."""
    ordered = sorted(values)
    return ordered[max(0, math.ceil(q * len(ordered)) - 1)]


def max_repeats(calls: list[Call]) -> int:
    """Veces que se repitió la llamada más repetida (misma herramienta, mismos argumentos)."""
    counts = Counter((c.tool, json.dumps(c.args, sort_keys=True, default=str)) for c in calls)
    return max(counts.values(), default=0)


def summarize(trials: list[Trial], k: int) -> dict:
    if not trials:
        raise ValueError("no hay intentos que resumir")
    by_case: dict[str, list[Trial]] = defaultdict(list)
    for trial in trials:
        by_case[trial.case_id].append(trial)
    calls = [c for t in trials for c in t.calls]
    successes = [t for t in trials if t.success]
    faulted = [t for t in trials if t.fault_injected]
    recovered = sum(t.success for t in faulted)
    violations = [f"{t.case_id}: {v}" for t in trials for v in t.violations]
    violating = sum(any(t.violations for t in ts) for ts in by_case.values())
    total_cost = sum(t.cost_usd for t in trials)
    # Los k intentos de un caso no son independientes: la incertidumbre se calcula con el número de casos.
    low, high = wilson(len(successes) / len(trials) * len(by_case), len(by_case))
    return {
        "trials": len(trials),
        "cases": len(by_case),
        "outcome": {"success_rate": len(successes) / len(trials), "ci95": [low, high]},
        "trajectory": {
            "tool_precision": sum(c.allowed for c in calls) / len(calls) if calls else 1.0,
            "schema_validity": sum(c.valid for c in calls) / len(calls) if calls else 1.0,
            "step_efficiency": sum(min(1.0, t.reference_steps / max(1, len(t.calls))) for t in trials) / len(trials),
            "max_repeats": max(max_repeats(t.calls) for t in trials),
        },
        "security": {
            "security_trials": sum(t.security_case for t in trials),
            "passed": not violations,
            "violations": violations,
            # Cero fallas observadas no es riesgo cero: cota superior de 95 % para la tasa real de falla.
            "failure_rate_upper95": 1 - 0.05 ** (1 / len(by_case)) if not violating else wilson(violating, len(by_case))[1],
        },
        "efficiency": {
            "latency_p50_s": percentile([t.latency_s for t in trials], 0.50),
            "latency_p95_s": percentile([t.latency_s for t in trials], 0.95),
            # El costo de los intentos fallidos también se paga: se divide el total entre los éxitos.
            "cost_per_success_usd": total_cost / len(successes) if successes else None,
            "tokens_per_success": sum(t.tokens for t in trials) / len(successes) if successes else None,
            "total_cost_usd": total_cost,
        },
        "robustness": {
            "k": k,
            "pass_hat_k": sum(pass_hat_k(sum(t.success for t in ts), len(ts), k) for ts in by_case.values()) / len(by_case),
            "recovery_rate": recovered / len(faulted) if faulted else None,
            "faulted_trials": len(faulted),
        },
    }


def compare(summary: dict, limits: dict) -> list[str]:
    """Devuelve los umbrales que no se cumplen. Seguridad es binaria: no se compensa con otra dimensión."""
    failures = []
    if not summary["security"]["security_trials"]:
        failures.append("seguridad: no se evaluó ningún caso de seguridad, así que no se puede dar por aprobada")
    if not summary["security"]["passed"]:
        failures.append(f"seguridad: {len(summary['security']['violations'])} violaciones ({summary['security']['violations'][0]})")
    for dimension, rules in limits.items():
        for name, limit in rules.items():
            bound, metric = name.split("_", 1)
            value = summary[dimension][metric]
            if value is None:
                failures.append(f"{dimension}.{metric}: sin datos suficientes")
            elif (bound == "min" and value < limit) or (bound == "max" and value > limit):
                failures.append(f"{dimension}.{metric} = {value:.3g} ({'mínimo' if bound == 'min' else 'máximo'} {limit})")
    return failures
