import hashlib
import json
import re
import threading
import time
from datetime import datetime, timedelta, timezone
from difflib import SequenceMatcher
from typing import List, Optional, Sequence
from urllib.error import HTTPError, URLError
from urllib.parse import urlsplit, urlunsplit
from urllib.request import Request, urlopen

from sqlalchemy.orm import Session

from app.core.config import settings
from app.db import SessionLocal
from app.db.models import Restaurant, RiskEvidence, RiskScoreHistory, SourceRefresh

SOURCE_TYPES = ("official", "news", "public_report", "business_response")

_FRESHNESS_SETTINGS = {
    "official": "OFFICIAL_SOURCE_FRESHNESS_HOURS",
    "news": "NEWS_SOURCE_FRESHNESS_HOURS",
    "public_report": "PUBLIC_REPORT_SOURCE_FRESHNESS_HOURS",
    "business_response": "BUSINESS_RESPONSE_SOURCE_FRESHNESS_HOURS",
}

_SEARCH_TERMS = {
    "official": (
        "food safety inspection hygiene violation official notice FSSAI",
        "food safety findings enforcement inspection report",
    ),
    "news": (
        "food hygiene safety inspection news report",
        "food contamination pest or sanitation news",
        "FSSAI licence suspension enforcement notice",
    ),
    "public_report": (
        "public hygiene cleanliness pest food handling review complaint",
        "food contamination sanitation review",
    ),
    "business_response": (
        "restaurant hygiene food safety response statement",
        "restaurant corrective action sanitation inspection response",
    ),
}

_DOMAIN_FILTERS = {
    "official": (
        "fssai.gov.in",
        "foscos.fssai.gov.in",
        "telangana.gov.in",
        "tg.gov.in",
        "ghmc.gov.in",
    ),
    "news": (
        "thehindu.com",
        "timesofindia.indiatimes.com",
        "telanganatoday.com",
        "deccanchronicle.com",
        "ndtv.com",
        "indianexpress.com",
        "news18.com",
        "thesouthfirst.com",
        "hyderabadmail.com",
        "hospitalitybizindia.com",
    ),
    "public_report": (
        "reddit.com",
        "tripadvisor.in",
        "tripadvisor.com",
        "zomato.com",
        "swiggy.com",
        "justdial.com",
        "google.com",
    ),
}

_HYGIENE_TERMS = {
    "pest_activity": (
        "pest",
        "rodent",
        "rat infestation",
        "cockroach",
        "insect infestation",
        "vermin",
    ),
    "food_storage": (
        "food storage",
        "improper storage",
        "temperature control",
        "cold storage",
        "stored at",
    ),
    "food_handling": (
        "food handling",
        "cross contamination",
        "cross-contamination",
        "unsafe handling",
        "food handler",
    ),
    "cleanliness": (
        "unhygienic",
        "unsanitary",
        "poor sanitation",
        "dirty kitchen",
        "unclean kitchen",
        "lack of cleanliness",
    ),
    "contamination": (
        "contaminated food",
        "food contamination",
        "foreign object",
        "food poisoning",
    ),
    "expired_ingredients": (
        "expired food",
        "expired ingredients",
        "out-of-date",
        "past its expiry",
    ),
    "water_quality": (
        "unsafe water",
        "contaminated water",
        "water quality",
    ),
    "staff_hygiene": (
        "staff hygiene",
        "employee hygiene",
        "hand washing",
        "unwashed hands",
    ),
    "kitchen_hygiene": (
        "kitchen hygiene",
        "kitchen sanitation",
        "food preparation area",
    ),
    "food_safety_enforcement": (
        "food safety violation",
        "food safety violations",
        "licence suspended",
        "licences suspended",
        "license suspended",
        "licenses suspended",
        "show cause notice",
        "show-cause notice",
        "improvement notice",
        "food safety enforcement",
    ),
}

_RESPONSE_TERMS = (
    "corrective action",
    "we have cleaned",
    "we cleaned",
    "staff training",
    "sanitized",
    "sanitised",
    "disposed of",
    "replaced equipment",
    "food safety measures",
)

_SEVERITY_PATTERN = re.compile(
    r"\b(critical|major|moderate|minor)\s+(?:hygiene\s+)?violation\b"
    r"|\bseverity\s*[:=-]\s*(critical|major|moderate|minor)\b",
    re.IGNORECASE,
)

_SCHEDULE_LOCK = threading.Lock()
_ACTIVE_LOCK = threading.Lock()
_ACTIVE_JOBS = set()
_REQUEST_RATE_LOCK = threading.Lock()
_LAST_REQUEST_AT = 0.0


class EvidenceSourceError(Exception):
    pass


class TavilyEvidenceProvider:
    def __init__(self) -> None:
        self.api_key = settings.TAVILY_API_KEY.strip()
        self.api_url = settings.TAVILY_API_URL
        self.timeout = settings.EVIDENCE_SEARCH_TIMEOUT_SECONDS
        self.max_results = settings.EVIDENCE_SEARCH_MAX_RESULTS

    def search(self, restaurant: Restaurant, source_type: str) -> List[dict]:
        if not self.api_key:
            raise EvidenceSourceError("TAVILY_API_KEY is not configured.")

        results_by_url = {}
        locality = restaurant.branch_name or restaurant.address
        aliases = " ".join(restaurant.alias_list[:3])
        for search_terms in _SEARCH_TERMS[source_type]:
            payload = {
                "api_key": self.api_key,
                "query": (
                    f'"{restaurant.name}" "{locality}" {restaurant.city} '
                    f"{restaurant.state} {aliases} India {search_terms}"
                ),
                "search_depth": "advanced",
                "include_raw_content": True,
                "max_results": self.max_results,
            }
            if source_type in _DOMAIN_FILTERS:
                payload["include_domains"] = list(_DOMAIN_FILTERS[source_type])
            response = self._request(payload)
            if not isinstance(response, dict) or not isinstance(
                response.get("results"), list
            ):
                raise EvidenceSourceError(
                    "Evidence search provider returned an invalid result list."
                )
            for result in response.get("results", []):
                if not isinstance(result, dict):
                    continue
                url = _canonical_url(result.get("url"))
                if url:
                    results_by_url.setdefault(url, result)
        return list(results_by_url.values())

    def _request(self, payload: dict) -> dict:
        global _LAST_REQUEST_AT
        with _REQUEST_RATE_LOCK:
            min_interval = max(0.0, settings.EVIDENCE_SEARCH_MIN_INTERVAL_SECONDS)
            wait = min_interval - (time.monotonic() - _LAST_REQUEST_AT)
            if wait > 0:
                time.sleep(wait)
            _LAST_REQUEST_AT = time.monotonic()
        request = Request(
            self.api_url,
            data=json.dumps(payload).encode("utf-8"),
            headers={"Content-Type": "application/json"},
            method="POST",
        )
        for attempt in range(2):
            try:
                with urlopen(request, timeout=self.timeout) as response:
                    try:
                        return json.loads(response.read().decode("utf-8"))
                    except (UnicodeDecodeError, json.JSONDecodeError) as error:
                        raise EvidenceSourceError(
                            "Evidence search provider returned an invalid response."
                        ) from error
            except HTTPError as error:
                if attempt == 0 and (error.code == 429 or error.code >= 500):
                    try:
                        retry_delay = float(error.headers.get("Retry-After", "1"))
                    except (AttributeError, TypeError, ValueError):
                        retry_delay = 1.0
                    time.sleep(min(5.0, max(0.5, retry_delay)))
                    continue
                raise EvidenceSourceError(
                    f"Evidence search provider returned HTTP {error.code}."
                ) from error
            except (TimeoutError, URLError, OSError) as error:
                if attempt == 0:
                    time.sleep(0.5)
                    continue
                raise EvidenceSourceError(
                    "Evidence search provider could not be reached."
                ) from error
        raise EvidenceSourceError("Evidence search provider failed after retry.")


def source_statuses(
    db: Session,
    restaurant_id: int,
    now: Optional[datetime] = None,
) -> List[dict]:
    now = now or _utcnow()
    states = {
        row.source_type: row
        for row in db.query(SourceRefresh)
        .filter(SourceRefresh.restaurant_id == restaurant_id)
        .all()
    }
    statuses = []
    for source_type in SOURCE_TYPES:
        state = states.get(source_type)
        last_attempted = state.last_attempted_at if state else None
        last_succeeded = state.last_succeeded_at if state else None
        retrieval_status = state.retrieval_status if state else "never"
        freshness_hours = max(
            1, int(getattr(settings, _FRESHNESS_SETTINGS[source_type]))
        )
        active = _is_active(state, now)
        if active:
            freshness_status = "processing"
        elif last_succeeded is not None and now - _naive_utc(last_succeeded) <= timedelta(
            hours=freshness_hours
        ):
            freshness_status = "fresh"
        elif last_succeeded is not None:
            freshness_status = "stale"
        else:
            freshness_status = "unavailable"

        retry_minutes = max(1, settings.EVIDENCE_SOURCE_RETRY_MINUTES)
        retry_cooling_down = (
            retrieval_status == "failed"
            and last_attempted is not None
            and now - _naive_utc(last_attempted) < timedelta(minutes=retry_minutes)
        )
        statuses.append(
            {
                "source_type": source_type,
                "retrieval_status": retrieval_status,
                "freshness_status": freshness_status,
                "last_attempted_at": _iso(last_attempted),
                "last_succeeded_at": _iso(last_succeeded),
                "error": state.error_detail if state else None,
                "refresh_eligible": not active and not retry_cooling_down,
                "processing": active,
                "freshness_hours": freshness_hours,
            }
        )
    return statuses


def queue_stale_sources(
    db: Session,
    restaurant_id: int,
    requested_sources: Optional[Sequence[str]] = None,
    force: bool = False,
) -> List[str]:
    with _SCHEDULE_LOCK:
        now = _utcnow()
        statuses = {
            item["source_type"]: item
            for item in source_statuses(db, restaurant_id, now)
        }
        candidates = list(requested_sources or SOURCE_TYPES)
        selected = [
            source_type
            for source_type in candidates
            if source_type in SOURCE_TYPES
            and (
                force
                or statuses[source_type]["refresh_eligible"]
            )
            and not statuses[source_type]["processing"]
            and (
                force
                or statuses[source_type]["freshness_status"] != "fresh"
            )
        ]
        if not selected:
            return []

        for source_type in selected:
            state = (
                db.query(SourceRefresh)
                .filter(
                    SourceRefresh.restaurant_id == restaurant_id,
                    SourceRefresh.source_type == source_type,
                )
                .first()
            )
            if state is None:
                state = SourceRefresh(
                    restaurant_id=restaurant_id,
                    source_type=source_type,
                )
                db.add(state)
            state.last_attempted_at = now
            state.retrieval_status = "queued"
            state.error_detail = None
        _update_restaurant_freshness(db, restaurant_id)
        db.commit()
        return selected


def refresh_sources(
    restaurant_id: int,
    source_types: Sequence[str],
    provider=None,
) -> None:
    provider = provider or TavilyEvidenceProvider()
    any_evidence_changed = False
    with SessionLocal() as db:
        restaurant = db.query(Restaurant).filter(Restaurant.id == restaurant_id).first()
        if restaurant is None:
            return

        for source_type in source_types:
            job_key = (restaurant_id, source_type)
            with _ACTIVE_LOCK:
                if job_key in _ACTIVE_JOBS:
                    continue
                _ACTIVE_JOBS.add(job_key)
            try:
                state = _get_or_create_source_state(db, restaurant_id, source_type)
                state.retrieval_status = "running"
                db.commit()

                try:
                    raw_results = provider.search(restaurant, source_type)
                except EvidenceSourceError as error:
                    state = _get_or_create_source_state(
                        db, restaurant_id, source_type
                    )
                    state.retrieval_status = "failed"
                    state.error_detail = str(error)[:1000]
                    _update_restaurant_freshness(db, restaurant_id)
                    db.commit()
                    continue
                changed = False
                for result in raw_results:
                    candidate = normalize_candidate(
                        restaurant,
                        source_type,
                        result,
                        retrieved_at=_utcnow(),
                    )
                    if candidate is not None:
                        changed = _upsert_evidence(db, restaurant, candidate) or changed

                state = _get_or_create_source_state(db, restaurant_id, source_type)
                state.retrieval_status = "succeeded"
                state.last_succeeded_at = _utcnow()
                state.error_detail = None
                restaurant.last_updated_at = state.last_succeeded_at
                restaurant.updated_at = state.last_succeeded_at
                _update_corroboration_statuses(db, restaurant_id)
                _update_restaurant_freshness(db, restaurant_id)
                db.commit()
                any_evidence_changed = any_evidence_changed or changed
            finally:
                with _ACTIVE_LOCK:
                    _ACTIVE_JOBS.discard(job_key)

        if any_evidence_changed:
            save_risk_score_snapshot(db, restaurant_id)
            db.commit()


def normalize_candidate(
    restaurant: Restaurant,
    source_type: str,
    result: dict,
    retrieved_at: Optional[datetime] = None,
) -> Optional[dict]:
    if source_type not in SOURCE_TYPES:
        return None
    source_url = _canonical_url(result.get("url"))
    if not source_url:
        return None
    host = urlsplit(source_url).hostname or ""
    if not _trusted_source_host(host, source_type, restaurant):
        return None

    title = str(result.get("title") or "").strip()[:200]
    original_text = str(result.get("raw_content") or result.get("content") or "").strip()
    original_text = original_text[:12000]
    matching_text = _normalize_text(f"{title} {original_text}")
    identity_values = [restaurant.name, *restaurant.alias_list]
    if not any(_contains_phrase(matching_text, value) for value in identity_values if value):
        return None

    locality = restaurant.branch_name or restaurant.address
    locality_values = [
        value.strip()
        for value in re.split(r"[/,|]", locality or "")
        if value.strip()
    ]
    branch_matched = not locality_values or any(
        _contains_phrase(matching_text, value) for value in locality_values
    )
    city_level_news_match = (
        source_type == "news"
        and not branch_matched
        and _contains_phrase(matching_text, restaurant.city)
    )
    if not branch_matched and not city_level_news_match:
        return None

    category = _hygiene_category(matching_text)
    if source_type == "business_response":
        if not any(term in matching_text for term in _RESPONSE_TERMS):
            return None
        category = category or "corrective_action"
    elif category is None:
        return None

    published_at = _parse_datetime(result.get("published_date"))
    incident_at = _parse_incident_date(original_text)
    retrieved_at = retrieved_at or _utcnow()
    occurred_at = incident_at or published_at or retrieved_at
    official_verified = (
        source_type == "official"
        and bool(result.get("raw_content"))
        and _is_official_host(host)
    )
    if official_verified:
        evidence_status = "OFFICIAL_VERIFIED"
    elif source_type == "business_response" and _is_brand_host(host, restaurant):
        evidence_status = "RESTAURANT_REPORTED"
    elif source_type == "business_response":
        evidence_status = "UNKNOWN"
    elif source_type in {"news", "public_report"}:
        evidence_status = "UNVERIFIED"
    else:
        evidence_status = "UNKNOWN"

    severity = (
        _explicit_severity(original_text)
        if official_verified
        else None
    )
    summary = _relevant_excerpt(original_text or title, category)
    if city_level_news_match:
        summary = (
            f"{summary} The report names this restaurant and city but does not "
            "identify this branch."
        )
    incident_key = None
    if incident_at:
        incident_key = _digest(
            f"{restaurant.id}|{category}|{incident_at.date().isoformat()}"
        )
    dedupe_key = _digest(f"{restaurant.id}|{source_type}|{source_url}")
    corrective_action = (
        _relevant_excerpt(original_text, "corrective_action")
        if source_type == "business_response"
        else None
    )
    return {
        "source_type": source_type,
        "title": title or f"{category.replace('_', ' ').title()} report",
        "summary": summary[:2000] or title,
        "category": category,
        "source_name": host[:160],
        "source_url": source_url[:500],
        "occurred_at": occurred_at,
        "published_at": published_at,
        "incident_at": incident_at,
        "branch_name": (
            restaurant.branch_name or locality[:160]
            if branch_matched
            else "Branch not specified in source"
        ),
        "original_text": original_text,
        "evidence_status": evidence_status,
        "matching_confidence": 100 if branch_matched else 65,
        "dedupe_key": dedupe_key,
        "incident_key": incident_key,
        "corroborating_urls": "[]",
        "corrective_action": corrective_action,
        "corrective_action_status": (
            "restaurant_reported"
            if corrective_action and evidence_status == "RESTAURANT_REPORTED"
            else "unverified"
            if corrective_action
            else None
        ),
        "retrieved_at": retrieved_at,
        "verified": official_verified,
        "severity": severity,
        "confidence_score": (
            100
            if official_verified
            else 45
            if city_level_news_match
            else 60
            if source_type == "news"
            else 40
        ),
        "response_status": (
            "restaurant_reported"
            if source_type == "business_response"
            and evidence_status == "RESTAURANT_REPORTED"
            else "unverified"
            if source_type == "business_response"
            else None
        ),
    }


def save_risk_score_snapshot(db: Session, restaurant_id: int) -> Optional[RiskScoreHistory]:
    from app.risk import calculate_risk

    evidence = (
        db.query(RiskEvidence)
        .filter(RiskEvidence.restaurant_id == restaurant_id)
        .order_by(RiskEvidence.id.asc())
        .all()
    )
    fingerprint_values = [
        {
            "id": item.id,
            "source_type": item.source_type,
            "category": item.category,
            "occurred_at": _iso(item.incident_at or item.occurred_at),
            "verified": item.verified,
            "evidence_status": item.evidence_status,
            "severity": item.severity,
            "confidence_score": item.confidence_score,
            "incident_key": item.incident_key,
        }
        for item in evidence
    ]
    fingerprint = _digest(
        json.dumps(
            {"model_version": 2, "evidence": fingerprint_values},
            sort_keys=True,
        )
    )
    existing = (
        db.query(RiskScoreHistory)
        .filter(
            RiskScoreHistory.restaurant_id == restaurant_id,
            RiskScoreHistory.evidence_fingerprint == fingerprint,
        )
        .first()
    )
    if existing is not None:
        return existing

    summary = calculate_risk(db, restaurant_id)
    factors = summary["factors"]
    score = summary["score"]
    score_basis = summary["score_basis"]
    if score is None:
        explanation = (
            "Risk score unavailable because no eligible official, news, or public "
            "signal qualifies."
        )
    else:
        label = "Official risk score" if score_basis == "official" else "Provisional signal score"
        explanation = (
            f"{label} {score}/100 calculated using R = 0.40V + 0.25T + "
            f"0.20F + 0.15C; V={factors['V']}, T={factors['T']}, "
            f"F={factors['F']}, C={factors['C']}."
        )
    history = RiskScoreHistory(
        restaurant_id=restaurant_id,
        risk_score=score,
        factor_values=json.dumps(factors, sort_keys=True),
        evidence_ids=json.dumps(summary.get("contributing_evidence_ids", [])),
        evidence_fingerprint=fingerprint,
        explanation=explanation,
        calculated_at=_utcnow(),
    )
    db.add(history)
    db.flush()
    return history


def _upsert_evidence(db: Session, restaurant: Restaurant, candidate: dict) -> bool:
    db.flush()
    existing = (
        db.query(RiskEvidence)
        .filter(
            RiskEvidence.restaurant_id == restaurant.id,
            RiskEvidence.dedupe_key == candidate["dedupe_key"],
        )
        .first()
    )
    if existing is None:
        related = (
            db.query(RiskEvidence)
            .filter(
                RiskEvidence.restaurant_id == restaurant.id,
                RiskEvidence.source_type == candidate["source_type"],
                RiskEvidence.category == candidate["category"],
            )
            .all()
        )
        candidate_text = _normalize_text(candidate.get("original_text") or "")
        for item in related:
            existing_text = _normalize_text(item.original_text or "")
            same_story = (
                len(candidate_text) >= 60
                and len(existing_text) >= 60
                and SequenceMatcher(
                    None, existing_text, candidate_text
                ).ratio() >= 0.92
            )
            urls = _parse_json_list(item.corroborating_urls)
            if same_story:
                changed = False
                if (
                    candidate["source_url"] not in urls
                    and candidate["source_url"] != item.source_url
                ):
                    urls.append(candidate["source_url"])
                    item.corroborating_urls = json.dumps(urls)
                    changed = True
                if len(candidate_text) > len(existing_text):
                    item.original_text = candidate["original_text"]
                    item.summary = candidate["summary"]
                    changed = True
                if item.severity is None and candidate["severity"] is not None:
                    item.severity = candidate["severity"]
                    changed = True
                if candidate["verified"] and not item.verified:
                    item.verified = True
                    item.evidence_status = candidate["evidence_status"]
                    changed = True
                if (
                    candidate["confidence_score"] is not None
                    and (
                        item.confidence_score is None
                        or candidate["confidence_score"] > item.confidence_score
                    )
                ):
                    item.confidence_score = candidate["confidence_score"]
                    changed = True
                if candidate["incident_at"] and not item.incident_at:
                    item.incident_at = candidate["incident_at"]
                    item.occurred_at = candidate["occurred_at"]
                    item.incident_key = candidate["incident_key"]
                    changed = True
                if candidate["published_at"] and not item.published_at:
                    item.published_at = candidate["published_at"]
                    changed = True
                return changed
    if existing is None:
        existing = RiskEvidence(
            restaurant_id=restaurant.id,
            **candidate,
        )
        db.add(existing)
        return True

    changed = False
    for field, value in candidate.items():
        if field in {"corroborating_urls", "corroborating_evidence_ids"} and getattr(
            existing, field
        ):
            continue
        if getattr(existing, field) != value:
            setattr(existing, field, value)
            changed = True
    return changed


def _get_or_create_source_state(
    db: Session,
    restaurant_id: int,
    source_type: str,
) -> SourceRefresh:
    state = (
        db.query(SourceRefresh)
        .filter(
            SourceRefresh.restaurant_id == restaurant_id,
            SourceRefresh.source_type == source_type,
        )
        .first()
    )
    if state is None:
        state = SourceRefresh(restaurant_id=restaurant_id, source_type=source_type)
        db.add(state)
        db.flush()
    return state


def _update_corroboration_statuses(db: Session, restaurant_id: int) -> None:
    db.flush()
    evidence = (
        db.query(RiskEvidence)
        .filter(
            RiskEvidence.restaurant_id == restaurant_id,
            RiskEvidence.incident_key.is_not(None),
            RiskEvidence.source_type.in_(("official", "news", "public_report")),
        )
        .all()
    )
    evidence_by_incident = {}
    for item in evidence:
        evidence_by_incident.setdefault(item.incident_key, []).append(item)

    for incident_records in evidence_by_incident.values():
        independent_ids = {item.id: set() for item in incident_records}
        for index, first in enumerate(incident_records):
            first_host = (urlsplit(first.source_url or "").hostname or "").casefold()
            first_text = _normalize_text(first.original_text or first.summary)
            for second in incident_records[index + 1:]:
                second_host = (urlsplit(second.source_url or "").hostname or "").casefold()
                second_text = _normalize_text(second.original_text or second.summary)
                if (
                    first_host
                    and second_host
                    and first_host != second_host
                    and SequenceMatcher(None, first_text, second_text).ratio() < 0.92
                ):
                    independent_ids[first.id].add(second.id)
                    independent_ids[second.id].add(first.id)

        all_urls = []
        for item in incident_records:
            all_urls.extend(
                url
                for url in [
                    item.source_url,
                    *_parse_json_list(item.corroborating_urls),
                ]
                if url and url not in all_urls
            )
        for item in incident_records:
            peer_ids = sorted(independent_ids[item.id])
            if item.source_type in {"news", "public_report"}:
                item.evidence_status = (
                    "CORROBORATED" if peer_ids else "UNVERIFIED"
                )
            item.corroborating_evidence_ids = json.dumps(peer_ids)
            item.corroborating_urls = json.dumps(
                [url for url in all_urls if url != item.source_url]
            )


def _update_restaurant_freshness(db: Session, restaurant_id: int) -> None:
    restaurant = db.query(Restaurant).filter(Restaurant.id == restaurant_id).first()
    if restaurant is None:
        return
    sources = source_statuses(db, restaurant_id)
    freshness = {item["freshness_status"] for item in sources}
    if "processing" in freshness:
        restaurant.freshness_status = "processing"
    elif "stale" in freshness:
        restaurant.freshness_status = "stale"
    elif freshness == {"fresh"}:
        restaurant.freshness_status = "fresh"
    elif "fresh" in freshness or "stale" in freshness:
        restaurant.freshness_status = "partial"
    else:
        restaurant.freshness_status = "unavailable"


def _is_active(state: Optional[SourceRefresh], now: datetime) -> bool:
    if state is None or state.retrieval_status not in {"queued", "running"}:
        return False
    if state.last_attempted_at is None:
        return False
    max_age = max(1, settings.EVIDENCE_REFRESH_STUCK_MINUTES)
    return now - _naive_utc(state.last_attempted_at) < timedelta(minutes=max_age)


def _trusted_source_host(host: str, source_type: str, restaurant: Restaurant) -> bool:
    host = host.casefold().rstrip(".")
    if source_type == "official":
        return _is_official_host(host)
    if source_type in _DOMAIN_FILTERS:
        return any(_host_in_domain(host, domain) for domain in _DOMAIN_FILTERS[source_type])
    if source_type == "business_response":
        return _is_brand_host(host, restaurant) or any(
            _host_in_domain(host, domain)
            for domain in ("instagram.com", "facebook.com", "x.com", "twitter.com")
        )
    return False


def _is_official_host(host: str) -> bool:
    return any(_host_in_domain(host, domain) for domain in _DOMAIN_FILTERS["official"])


def _is_brand_host(host: str, restaurant: Restaurant) -> bool:
    brand_tokens = [
        token
        for token in _normalize_text(restaurant.name).split()
        if token not in {"restaurant", "cafe", "the", "of", "and"}
    ]
    return bool(brand_tokens and all(token in host for token in brand_tokens))


def _host_in_domain(host: str, domain: str) -> bool:
    return host == domain or host.endswith(f".{domain}")


def _hygiene_category(text: str) -> Optional[str]:
    for category, terms in _HYGIENE_TERMS.items():
        if any(_contains_phrase(text, term) for term in terms):
            return category
    return None


def _explicit_severity(text: str) -> Optional[str]:
    match = _SEVERITY_PATTERN.search(text)
    if not match:
        return None
    return next((value.lower() for value in match.groups() if value), None)


def _relevant_excerpt(text: str, category: str) -> str:
    paragraphs = [
        re.sub(r"\s+", " ", paragraph).strip()
        for paragraph in re.split(r"(?<=[.!?])\s+|\n+", text)
    ]
    terms = _HYGIENE_TERMS.get(category, _RESPONSE_TERMS)
    selected = [
        paragraph
        for paragraph in paragraphs
        if any(_contains_phrase(_normalize_text(paragraph), term) for term in terms)
    ]
    excerpt = " ".join(selected[:3]) or " ".join(paragraphs[:2])
    return excerpt[:2000]


def _parse_incident_date(text: str) -> Optional[datetime]:
    match = re.search(r"\b(20\d{2}-\d{2}-\d{2})\b", text)
    return _parse_datetime(match.group(1)) if match else None


def _parse_datetime(value) -> Optional[datetime]:
    if not value:
        return None
    try:
        parsed = datetime.fromisoformat(str(value).replace("Z", "+00:00"))
    except (TypeError, ValueError):
        return None
    return _naive_utc(parsed)


def _canonical_url(value) -> Optional[str]:
    try:
        parts = urlsplit(str(value or "").strip())
    except ValueError:
        return None
    if (
        parts.scheme.casefold() != "https"
        or not parts.hostname
        or parts.username is not None
        or parts.password is not None
    ):
        return None
    return urlunsplit(
        ("https", parts.netloc.casefold(), parts.path.rstrip("/"), "", "")
    )


def _normalize_text(value: str) -> str:
    value = value.casefold()
    value = re.sub(r"[^a-z0-9]+", " ", value)
    return " ".join(value.split())


def _contains_phrase(text: str, phrase: str) -> bool:
    normalized_phrase = _normalize_text(phrase)
    if not normalized_phrase:
        return False
    return f" {normalized_phrase} " in f" {text} "


def _digest(value: str) -> str:
    return hashlib.sha256(value.encode("utf-8")).hexdigest()


def _parse_json_list(value: Optional[str]) -> list:
    try:
        parsed = json.loads(value or "[]")
    except (TypeError, ValueError):
        return []
    return parsed if isinstance(parsed, list) else []


def _iso(value: Optional[datetime]) -> Optional[str]:
    return _naive_utc(value).isoformat() + "Z" if value else None


def _naive_utc(value: datetime) -> datetime:
    if value.tzinfo is None:
        return value
    return value.astimezone(timezone.utc).replace(tzinfo=None)


def _utcnow() -> datetime:
    return datetime.now(timezone.utc).replace(tzinfo=None)
