"""Small, framework-independent helpers shared by risk-facing views."""

from typing import Dict


RISK_WEIGHTS = {"V": 0.40, "T": 0.25, "F": 0.20, "C": 0.15}


def calculate_risk_breakdown(
    violation_severity: float,
    time_factor: float,
    frequency: float,
    corroboration: float,
) -> Dict[str, object]:
    """Return normalized risk factors and their documented weighted score.

    Values are clipped because map payloads can be assembled from imported
    evidence as well as records created through the API.
    """
    factors = {
        "V": _normalize(violation_severity),
        "T": _normalize(time_factor),
        "F": _normalize(frequency),
        "C": _normalize(corroboration),
    }
    risk_score = sum(factors[key] * RISK_WEIGHTS[key] for key in RISK_WEIGHTS)
    return {
        "risk_score": round(risk_score, 1),
        "components": factors,
    }


def _normalize(value: float) -> float:
    return round(max(0.0, min(100.0, float(value))), 1)
