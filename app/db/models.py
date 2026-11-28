from datetime import datetime, timezone
import math
import json

from sqlalchemy import (
    Boolean,
    Column,
    DateTime,
    Enum,
    Float,
    ForeignKey,
    Integer,
    String,
    Table,
    Text,
    UniqueConstraint,
)
from sqlalchemy.orm import declarative_base, relationship

Base = declarative_base()


def _utcnow_naive() -> datetime:
    return datetime.now(timezone.utc).replace(tzinfo=None)


review_tag = Table(
    "review_tag",
    Base.metadata,
    Column("review_id", ForeignKey("reviews.id"), primary_key=True),
    Column("tag_id", ForeignKey("tags.id"), primary_key=True),
)


class User(Base):
    __tablename__ = "users"

    id = Column(Integer, primary_key=True, index=True)
    email = Column(String, unique=True, index=True, nullable=False)
    hashed_password = Column(String, nullable=False)
    is_active = Column(Boolean, default=True)
    is_owner = Column(Boolean, default=False)
    is_official = Column(Boolean, default=False)
    created_at = Column(DateTime, default=datetime.utcnow)


class Restaurant(Base):
    __tablename__ = "restaurants"

    id = Column(Integer, primary_key=True, index=True)
    owner_id = Column(Integer, ForeignKey("users.id"), nullable=True)
    name = Column(String, nullable=False, index=True)
    branch_name = Column(String(160), nullable=True)
    address = Column(String, nullable=False)
    city = Column(String, nullable=False)
    state = Column(String, nullable=False)
    country = Column(String, nullable=False)
    aliases = Column(Text, nullable=False, default="[]")
    identity_key = Column(String(64), nullable=True, unique=True)
    latitude = Column(Float, nullable=True)
    longitude = Column(Float, nullable=True)
    location_precision = Column(String(16), nullable=False, default="unknown")
    cuisine = Column(String, nullable=True)
    created_at = Column(DateTime, default=datetime.utcnow)
    updated_at = Column(DateTime, default=_utcnow_naive, onupdate=_utcnow_naive)
    last_updated_at = Column(DateTime, nullable=True)
    freshness_status = Column(String(16), nullable=False, default="unavailable")

    inspections = relationship("Inspection", back_populates="restaurant")
    reviews = relationship("Review", back_populates="restaurant")
    corrective_actions = relationship("CorrectiveAction", back_populates="restaurant")
    evidence_records = relationship("RiskEvidence", back_populates="restaurant")
    source_refreshes = relationship("SourceRefresh", back_populates="restaurant")
    risk_score_history = relationship("RiskScoreHistory", back_populates="restaurant")

    @property
    def alias_list(self) -> list:
        try:
            aliases = json.loads(self.aliases or "[]")
        except (TypeError, ValueError):
            return []
        return aliases if isinstance(aliases, list) else []

    @property
    def has_valid_coordinates(self) -> bool:
        return (
            self.latitude is not None
            and self.longitude is not None
            and math.isfinite(self.latitude)
            and math.isfinite(self.longitude)
            and -90 <= self.latitude <= 90
            and -180 <= self.longitude <= 180
        )

    @property
    def map_payload(self) -> dict:
        """A map-ready, evidence-based representation of this restaurant.

        Provisional community/media signals are distinguished from official
        inspection scores so neither is mistaken for the other.
        """
        from app.risk import calculate_risk_from_evidence

        evidence = list(self.evidence_records)
        risk = calculate_risk_from_evidence(evidence, self.id)
        score = risk["score"]
        score_basis = risk["score_basis"]

        latest_inspection = max(
            self.inspections,
            key=lambda inspection: inspection.inspection_date,
            default=None,
        )
        classification, colour = _risk_style(score)
        if score_basis == "provisional":
            classification = "Provisional signal"
            colour = "slate"

        return {
            "id": self.id,
            "name": self.name,
            "lat": self.latitude,
            "lng": self.longitude,
            "has_precise_location": (
                self.has_valid_coordinates and self.location_precision == "exact"
            ),
            "location_precision": self.location_precision,
            "address": self.address,
            "city": self.city,
            "state": self.state,
            "country": self.country,
            "risk_score": score,
            "risk_score_basis": score_basis,
            "risk_classification": classification,
            "risk_colour": colour,
            "last_inspection_date": (
                latest_inspection.inspection_date.isoformat()
                if latest_inspection
                else None
            ),
            "risk_breakdown": risk["factors"],
            "evidence_confidence": _evidence_confidence(evidence),
            "evidence_completeness": _evidence_completeness(evidence),
        }


class Inspection(Base):
    __tablename__ = "inspections"

    id = Column(Integer, primary_key=True, index=True)
    restaurant_id = Column(Integer, ForeignKey("restaurants.id"), nullable=False)
    inspector_name = Column(String, nullable=False)
    inspection_date = Column(DateTime, nullable=False)
    severity = Column(
        Enum("critical", "major", "moderate", "minor", name="severity"),
        nullable=False,
    )
    summary = Column(Text, nullable=True)
    source_url = Column(String, nullable=True)

    restaurant = relationship("Restaurant", back_populates="inspections")


class Review(Base):
    __tablename__ = "reviews"

    id = Column(Integer, primary_key=True, index=True)
    restaurant_id = Column(Integer, ForeignKey("restaurants.id"), nullable=False)
    user_name = Column(String, nullable=False)
    rating = Column(Integer, nullable=False)
    review_text = Column(Text, nullable=False)
    created_at = Column(DateTime, default=datetime.utcnow)
    language = Column(String, default="en")
    is_verified = Column(Boolean, default=False)

    restaurant = relationship("Restaurant", back_populates="reviews")
    tags = relationship("Tag", secondary=review_tag, back_populates="reviews")


class Tag(Base):
    __tablename__ = "tags"

    id = Column(Integer, primary_key=True, index=True)
    name = Column(String, unique=True, nullable=False)

    reviews = relationship("Review", secondary=review_tag, back_populates="tags")


class CorrectiveAction(Base):
    __tablename__ = "corrective_actions"

    id = Column(Integer, primary_key=True, index=True)
    restaurant_id = Column(Integer, ForeignKey("restaurants.id"), nullable=False)
    inspection_id = Column(Integer, ForeignKey("inspections.id"), nullable=True)
    description = Column(Text, nullable=False)
    submitted_at = Column(DateTime, default=datetime.utcnow)
    status = Column(
        Enum("submitted", "under_review", "verified", "rejected", name="ca_status"),
        default="submitted",
    )
    supporting_document_url = Column(String, nullable=True)

    restaurant = relationship("Restaurant", back_populates="corrective_actions")
    inspection = relationship("Inspection")


class RiskEvidence(Base):
    __tablename__ = "risk_evidence"
    __table_args__ = (
        UniqueConstraint(
            "restaurant_id",
            "dedupe_key",
            name="uq_risk_evidence_restaurant_dedupe",
        ),
    )

    id = Column(Integer, primary_key=True, index=True)
    restaurant_id = Column(Integer, ForeignKey("restaurants.id"), nullable=False, index=True)
    source_type = Column(
        Enum(
            "official",
            "news",
            "public_report",
            "business_response",
            name="risk_evidence_source",
        ),
        nullable=False,
    )
    title = Column(String(200), nullable=False)
    summary = Column(Text, nullable=False)
    category = Column(String(80), nullable=True, index=True)
    source_name = Column(String(160), nullable=False)
    source_url = Column(String(500), nullable=True)
    occurred_at = Column(DateTime, nullable=False)
    published_at = Column(DateTime, nullable=True)
    incident_at = Column(DateTime, nullable=True)
    branch_name = Column(String(160), nullable=True)
    original_text = Column(Text, nullable=True)
    evidence_status = Column(String(32), nullable=False, default="UNKNOWN")
    matching_confidence = Column(Integer, nullable=True)
    dedupe_key = Column(String(64), nullable=True)
    incident_key = Column(String(64), nullable=True, index=True)
    corroborating_urls = Column(Text, nullable=True)
    corroborating_evidence_ids = Column(Text, nullable=True)
    corrective_action = Column(Text, nullable=True)
    corrective_action_status = Column(String(40), nullable=True)
    retrieved_at = Column(DateTime, nullable=True)
    verified = Column(Boolean, default=False, nullable=False)
    severity = Column(
        Enum(
            "critical",
            "major",
            "moderate",
            "minor",
            name="risk_evidence_severity",
        ),
        nullable=True,
    )
    confidence_score = Column(Integer, nullable=True)
    response_status = Column(String(40), nullable=True)

    restaurant = relationship("Restaurant", back_populates="evidence_records")


class SourceRefresh(Base):
    __tablename__ = "source_refreshes"
    __table_args__ = (
        UniqueConstraint(
            "restaurant_id",
            "source_type",
            name="uq_source_refresh_restaurant_type",
        ),
    )

    id = Column(Integer, primary_key=True, index=True)
    restaurant_id = Column(Integer, ForeignKey("restaurants.id"), nullable=False, index=True)
    source_type = Column(String(32), nullable=False)
    last_attempted_at = Column(DateTime, nullable=True)
    last_succeeded_at = Column(DateTime, nullable=True)
    retrieval_status = Column(String(24), nullable=False, default="never")
    error_detail = Column(Text, nullable=True)

    restaurant = relationship("Restaurant", back_populates="source_refreshes")


class RiskScoreHistory(Base):
    __tablename__ = "risk_score_history"
    __table_args__ = (
        UniqueConstraint(
            "restaurant_id",
            "evidence_fingerprint",
            name="uq_risk_score_restaurant_fingerprint",
        ),
    )

    id = Column(Integer, primary_key=True, index=True)
    restaurant_id = Column(Integer, ForeignKey("restaurants.id"), nullable=False, index=True)
    risk_score = Column(Float, nullable=True)
    factor_values = Column(Text, nullable=False)
    evidence_ids = Column(Text, nullable=False)
    evidence_fingerprint = Column(String(64), nullable=False)
    explanation = Column(Text, nullable=False)
    calculated_at = Column(DateTime, nullable=False, default=datetime.utcnow)

    restaurant = relationship("Restaurant", back_populates="risk_score_history")


_SEVERITY_VALUES = {
    "critical": 100.0,
    "major": 70.0,
    "moderate": 40.0,
    "minor": 15.0,
}


def _severity_value(severity: str) -> float:
    return _SEVERITY_VALUES.get(str(severity), 0.0)


def _unique_official_findings(evidence):
    unique = {}
    for item in evidence:
        key = item.incident_key or f"evidence:{item.id}"
        current = unique.get(key)
        if current is None or _severity_value(item.severity) > _severity_value(
            current.severity
        ):
            unique[key] = item
    return list(unique.values())


def _naive_utc(value: datetime) -> datetime:
    """Normalize imported aware timestamps to the database's naive UTC form."""
    if value.tzinfo is None:
        return value
    return value.astimezone(timezone.utc).replace(tzinfo=None)


def _corroboration_factor(evidence) -> float:
    verified_public_categories = {
        item.category
        for item in evidence
        if item.source_type == "public_report" and item.verified and item.category
    }
    confidence_by_category = {}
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
    return (
        sum(confidence_by_category.values()) / len(confidence_by_category)
        if confidence_by_category
        else 0.0
    )


def _evidence_confidence(evidence) -> float:
    if not evidence:
        return 0.0
    values = [
        100.0 if item.verified else float(item.confidence_score or 0)
        for item in evidence
    ]
    return round(sum(values) / (100.0 * len(values)), 2)


def _evidence_completeness(evidence) -> float:
    if not evidence:
        return 0.0
    complete_fields = sum(
        bool(item.title and item.summary and item.source_name and item.occurred_at)
        for item in evidence
    )
    official_with_severity = sum(
        item.source_type != "official" or bool(item.severity) for item in evidence
    )
    return round(
        (complete_fields + official_with_severity) / (2.0 * len(evidence)), 2
    )


def _risk_style(score):
    if score is None:
        return "Unscored", "slate"
    if score <= 25:
        return "Low", "green"
    if score <= 50:
        return "Moderate", "yellow"
    if score <= 75:
        return "Elevated", "orange"
    return "High", "red"
