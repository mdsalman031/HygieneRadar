import json
from datetime import datetime
from typing import Dict, List, Literal, Optional

from pydantic import BaseModel, Field, field_validator


class RestaurantCreate(BaseModel):
    owner_id: Optional[int] = None
    name: str
    branch_name: Optional[str] = None
    address: str
    city: str
    state: str
    country: str
    aliases: List[str] = Field(default_factory=list)
    latitude: Optional[float] = None
    longitude: Optional[float] = None
    location_precision: Literal["exact", "approximate", "unknown"] = "unknown"
    cuisine: Optional[str] = None


class RestaurantResponse(RestaurantCreate):
    id: int
    created_at: datetime
    updated_at: Optional[datetime] = None
    last_updated_at: Optional[datetime] = None
    freshness_status: str = "unavailable"
    risk_score: Optional[float] = None
    risk_score_basis: str = "unavailable"
    risk_factors: Optional[Dict[str, float]] = None

    @field_validator("aliases", mode="before")
    @classmethod
    def decode_aliases(cls, value):
        if isinstance(value, str):
            try:
                value = json.loads(value)
            except ValueError:
                return []
        return value if isinstance(value, list) else []

    class Config:
        from_attributes = True


class RiskEvidenceResponse(BaseModel):
    id: int
    restaurant_id: int
    source_type: str
    title: str
    summary: str
    category: Optional[str] = None
    source_name: str
    source_url: Optional[str] = None
    occurred_at: datetime
    published_at: Optional[datetime] = None
    incident_at: Optional[datetime] = None
    branch_name: Optional[str] = None
    original_text: Optional[str] = None
    evidence_status: str = "UNKNOWN"
    matching_confidence: Optional[int] = None
    corroborating_urls: Optional[str] = None
    corroborating_evidence_ids: Optional[str] = None
    corrective_action: Optional[str] = None
    corrective_action_status: Optional[str] = None
    retrieved_at: Optional[datetime] = None
    verified: bool
    severity: Optional[str] = None
    confidence_score: Optional[int] = None
    response_status: Optional[str] = None
    classification: str

    class Config:
        from_attributes = True


class RiskSummaryResponse(BaseModel):
    restaurant_id: int
    score: Optional[float] = None
    score_basis: str = "unavailable"
    factors: Dict[str, float]
    contributions: Dict[str, float]
    evidence_counts: Dict[str, int]
    notes: Dict[str, str]
    contributing_evidence_ids: List[int] = Field(default_factory=list)


class SourceRefreshStatusResponse(BaseModel):
    source_type: str
    retrieval_status: str
    freshness_status: str
    last_attempted_at: Optional[datetime] = None
    last_succeeded_at: Optional[datetime] = None
    error: Optional[str] = None
    refresh_eligible: bool
    freshness_hours: int


class RestaurantReportResponse(BaseModel):
    restaurant: RestaurantResponse
    evidence: List[RiskEvidenceResponse]
    risk_summary: RiskSummaryResponse
    sources: List[SourceRefreshStatusResponse]
    last_updated_at: Optional[datetime] = None
    refresh_queued: List[str] = Field(default_factory=list)
    evidence_completeness: float = 0.0


class RefreshRequest(BaseModel):
    sources: Optional[List[Literal[
        "official", "news", "public_report", "business_response"
    ]]] = None
    force: bool = False


class InspectionCreate(BaseModel):
    restaurant_id: int
    inspector_name: str
    inspection_date: datetime
    severity: str
    summary: Optional[str] = None
    source_url: Optional[str] = None


class InspectionResponse(InspectionCreate):
    id: int

    class Config:
        from_attributes = True


class ReviewCreate(BaseModel):
    restaurant_id: int
    user_name: str
    rating: int
    review_text: str
    language: str = "en"
    is_verified: bool = False


class ReviewResponse(ReviewCreate):
    id: int
    created_at: datetime

    class Config:
        from_attributes = True
