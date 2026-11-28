from datetime import datetime, timezone
from typing import Dict, List
from urllib.parse import urlsplit

from sqlalchemy.orm import Session

from app.db.models import RiskEvidence, _unique_official_findings

SEVERITY_VALUES = {
    "critical": 100.0,
    "major": 70.0,
    "moderate": 40.0,
    "minor": 15.0,
}
WEIGHTS = {"V": 0.40, "T": 0.25, "F": 0.20, "C": 0.15}
TIME_HALF_LIFE_DAYS = 180.0
FREQUENCY_FINDINGS_TO_MAX = 4
SOURCE_LABELS = {
    "official": "Verified official finding",
    "news": "Unverified signal",
    "public_report": "Unverified allegation",
    "business_response": "Business response",
}


def calculate_risk(db: Session, restaurant_id: int) -> Dict:
    evidence = (
        db.query(RiskEvidence)
        .filter(RiskEvidence.restaurant_id == restaurant_id)
        .order_by(RiskEvidence.occurred_at.desc())
        .all()
    )
    return calculate_risk_from_evidence(evidence, restaurant_id)


def calculate_risk_from_evidence(
    evidence: List[RiskEvidence],
    restaurant_id: int,
) -> Dict:
    official_findings = [
        item
        for item in evidence
        if item.source_type == "official" and item.verified and item.severity
    ]
    official_findings = _unique_official_findings(official_findings)

    if official_findings:
        official_categories = {
            item.category for item in official_findings if item.category
        }
        supporting_signals = [
            item
            for item in _eligible_provisional_signals(evidence)
            if item.source_type in {"news", "public_report"}
            and item.category in official_categories
        ]
        existing_corroboration = _corroboration_factor(evidence)
        signal_corroboration = _provisional_corroboration_factor(
            supporting_signals
        )
        corroboration = max(existing_corroboration, signal_corroboration)
        severity_values = [SEVERITY_VALUES[item.severity] for item in official_findings]
        violation_severity = sum(severity_values) / len(severity_values)
        now = datetime.now(timezone.utc).replace(tzinfo=None)
        weighted_recency = 0.0
        severity_total = 0.0
        for item in official_findings:
            severity = SEVERITY_VALUES[item.severity]
            age_days = max(0.0, (now - item.occurred_at).total_seconds() / 86400)
            decay = 0.5 ** (age_days / TIME_HALF_LIFE_DAYS)
            weighted_recency += severity * decay
            severity_total += severity
        time_factor = 100.0 * weighted_recency / severity_total
        frequency = min(
            100.0,
            100.0 * len(official_findings) / FREQUENCY_FINDINGS_TO_MAX,
        )
        score = round(
            sum(
                factor_value * WEIGHTS[factor]
                for factor, factor_value in {
                    "V": violation_severity,
                    "T": time_factor,
                    "F": frequency,
                    "C": corroboration,
                }.items()
            ),
            1,
        )
        score_basis = "official"
        contributing = set(
            _contributing_evidence_ids(evidence, official_findings)
        )
        if signal_corroboration > existing_corroboration:
            contributing.update(
                item.id for item in supporting_signals if item.id is not None
            )
        contributing_evidence_ids = sorted(contributing)
    else:
        signal_evidence = _eligible_provisional_signals(evidence)
        if signal_evidence:
            violation_severity = _mean_source_confidence(signal_evidence)
            time_factor = _provisional_recency_factor(signal_evidence)
            frequency = min(
                100.0,
                100.0
                * len(
                    {
                        item.incident_key or item.category
                        for item in signal_evidence
                    }
                )
                / FREQUENCY_FINDINGS_TO_MAX,
            )
            corroboration = _provisional_corroboration_factor(signal_evidence)
            score = round(
                sum(
                    factor_value * WEIGHTS[factor]
                    for factor, factor_value in {
                        "V": violation_severity,
                        "T": time_factor,
                        "F": frequency,
                        "C": corroboration,
                    }.items()
                ),
                1,
            )
            score_basis = "provisional"
            contributing_evidence_ids = sorted(
                item.id for item in signal_evidence if item.id is not None
            )
        else:
            violation_severity = 0.0
            time_factor = 0.0
            frequency = 0.0
            score = None
            score_basis = "unavailable"
            corroboration = _corroboration_factor(evidence)
            contributing_evidence_ids = []

    factors = {
        "V": round(violation_severity, 1),
        "T": round(time_factor, 1),
        "F": round(frequency, 1),
        "C": round(corroboration, 1),
    }
    contributions = {
        factor: round(factors[factor] * weight, 1)
        for factor, weight in WEIGHTS.items()
    }
    counts = {
        source_type: sum(1 for item in evidence if item.source_type == source_type)
        for source_type in SOURCE_LABELS
    }
    return {
        "restaurant_id": restaurant_id,
        "score": score,
        "score_basis": score_basis,
        "factors": factors,
        "contributions": contributions,
        "evidence_counts": counts,
        "contributing_evidence_ids": contributing_evidence_ids,
        "notes": {
            "severity": (
                "Mean severity of verified official findings: critical 100, major 70, moderate 40, minor 15."
                if score_basis == "official"
                else "Provisional mode uses mean source confidence, not inferred violation severity."
            ),
            "time": (
                "Severity-weighted recency with a 180-day half-life."
                if score_basis == "official"
                else "Provisional reports use a 180-day half-life; missing event dates are neutral (50)."
            ),
            "frequency": (
                "25 points per verified official finding, capped at 100 after four findings."
                if score_basis == "official"
                else "25 points per distinct incident/category, capped at 100; repeated coverage does not count as a new incident."
            ),
            "corroboration": (
                "For official findings, the stronger of verified cross-source confidence or independent publisher corroboration for matching categories."
                if score_basis == "official"
                else "50 points for each additional independent publisher in a category, capped at 100."
            ),
            "unavailable": "No severity-graded official finding or eligible location-matched news/public signal is available.",
        },
    }


def _eligible_provisional_signals(
    evidence: List[RiskEvidence],
) -> List[RiskEvidence]:
    return [
        item
        for item in evidence
        if item.category
        and item.confidence_score is not None
        and item.confidence_score > 0
        and (
            item.source_type in {"news", "public_report"}
            or (
                item.source_type == "official"
                and item.verified
                and item.severity is None
            )
        )
    ]


def _publisher_key(item: RiskEvidence) -> str:
    host = urlsplit(item.source_url or "").hostname
    if host and host.casefold() not in {"news.google.com", "google.com"}:
        return host.casefold().removeprefix("www.")
    return (item.source_name or host or "unknown").strip().casefold()


def _distinct_publisher_signals(
    evidence: List[RiskEvidence],
) -> List[RiskEvidence]:
    selected = {}
    for item in evidence:
        key = (item.category, _publisher_key(item))
        current = selected.get(key)
        if current is None or (item.confidence_score or 0) > (
            current.confidence_score or 0
        ):
            selected[key] = item
    return list(selected.values())


def _mean_source_confidence(evidence: List[RiskEvidence]) -> float:
    signals = _distinct_publisher_signals(evidence)
    return sum(
        max(0.0, min(100.0, float(item.confidence_score or 0)))
        for item in signals
    ) / len(signals)


def _provisional_recency_factor(evidence: List[RiskEvidence]) -> float:
    signals = _distinct_publisher_signals(evidence)
    now = datetime.now(timezone.utc).replace(tzinfo=None)
    weighted_recency = 0.0
    confidence_total = 0.0
    for item in signals:
        confidence = max(0.0, min(100.0, float(item.confidence_score or 0)))
        event_date = item.incident_at or item.published_at
        if event_date is None:
            decay = 0.5
        else:
            if event_date.tzinfo is not None:
                event_date = event_date.astimezone(timezone.utc).replace(tzinfo=None)
            age_days = max(0.0, (now - event_date).total_seconds() / 86400)
            decay = 0.5 ** (age_days / TIME_HALF_LIFE_DAYS)
        weighted_recency += confidence * decay
        confidence_total += confidence
    return 100.0 * weighted_recency / confidence_total if confidence_total else 0.0


def _provisional_corroboration_factor(
    evidence: List[RiskEvidence],
) -> float:
    publishers_by_category = {}
    for item in evidence:
        publishers_by_category.setdefault(item.category, set()).add(
            _publisher_key(item)
        )
    if not publishers_by_category:
        return 0.0
    category_scores = [
        min(100.0, 50.0 * max(0, len(publishers) - 1))
        for publishers in publishers_by_category.values()
    ]
    return sum(category_scores) / len(category_scores)


def classify_evidence(evidence: List[RiskEvidence], item: RiskEvidence) -> str:
    if item.source_type == "official" and item.verified and item.severity:
        return SOURCE_LABELS["official"]
    if item.source_type == "official" and item.verified:
        return "Verified official source; severity not graded"
    if item.source_type == "business_response":
        return SOURCE_LABELS["business_response"]
    if item.evidence_status == "CORROBORATED":
        return "Corroborated signal"
    if item.source_type == "news":
        if item.category in _corroborated_categories(evidence):
            return "Corroborated signal"
        return SOURCE_LABELS["news"]
    if item.source_type == "public_report":
        if item.verified and item.category in _corroborated_categories(evidence):
            return "Corroborated signal"
        if item.verified:
            return "Verified public report"
        return SOURCE_LABELS["public_report"]
    return "Unclassified evidence"


def _corroboration_factor(evidence: List[RiskEvidence]) -> float:
    corroborated = _corroborated_news_confidences(evidence)
    for item in evidence:
        if (
            item.evidence_status == "CORROBORATED"
            and item.source_type in {"news", "public_report"}
            and item.category
            and item.confidence_score is not None
            and item.confidence_score >= 50
        ):
            corroborated[item.category] = max(
                corroborated.get(item.category, 0.0),
                float(item.confidence_score),
            )
    if not corroborated:
        return 0.0
    return sum(corroborated.values()) / len(corroborated)


def _corroborated_categories(evidence: List[RiskEvidence]) -> set:
    categories = set(_corroborated_news_confidences(evidence))
    categories.update(
        item.category
        for item in evidence
        if item.evidence_status == "CORROBORATED" and item.category
    )
    publishers_by_category = {}
    for item in _distinct_publisher_signals(
        _eligible_provisional_signals(evidence)
    ):
        if item.source_type in {"news", "public_report"}:
            publishers_by_category.setdefault(item.category, set()).add(
                _publisher_key(item)
            )
    categories.update(
        category
        for category, publishers in publishers_by_category.items()
        if len(publishers) >= 2
    )
    return categories


def _corroborated_news_confidences(evidence: List[RiskEvidence]) -> Dict[str, float]:
    verified_public_categories = {
        item.category
        for item in evidence
        if item.source_type == "public_report" and item.verified and item.category
    }
    confidence_by_category: Dict[str, float] = {}
    for item in evidence:
        if (
            item.source_type == "news"
            and item.category in verified_public_categories
            and item.category
            and item.confidence_score is not None
            and item.confidence_score >= 50
        ):
            confidence_by_category[item.category] = max(
                confidence_by_category.get(item.category, 0.0),
                float(item.confidence_score),
            )
    return confidence_by_category


def _contributing_evidence_ids(
    evidence: List[RiskEvidence],
    official_findings: List[RiskEvidence],
) -> List[int]:
    contributing = {item.id for item in official_findings if item.id is not None}
    if not official_findings:
        return []
    categories = _corroborated_categories(evidence)
    verified_public_categories = {
        item.category
        for item in evidence
        if item.source_type == "public_report"
        and item.verified
        and item.category in categories
    }
    for item in evidence:
        if (
            item.evidence_status == "CORROBORATED"
            and item.source_type in {"news", "public_report"}
        ):
            contributing.add(item.id)
        if (
            item.category in verified_public_categories
            and item.source_type == "public_report"
            and item.verified
        ):
            contributing.add(item.id)
        if (
            item.category in verified_public_categories
            and item.source_type == "news"
            and item.confidence_score is not None
            and item.confidence_score >= 50
        ):
            contributing.add(item.id)
    return sorted(contributing)
