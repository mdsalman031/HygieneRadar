"""Lightweight map and database-backed restaurant search APIs."""

from typing import Dict, List

from fastapi import APIRouter, Depends, Query
from sqlalchemy import and_, func, or_
from sqlalchemy.orm import Session

from app.db import get_db
from app.db.models import (
    Inspection,
    Restaurant,
    RiskEvidence,
    SourceRefresh,
    _risk_style,
)
from app.risk import calculate_risk_from_evidence

router = APIRouter(tags=["maps"])


@router.get("/restaurants/map", response_model=List[Dict])
def get_restaurants_for_map(db: Session = Depends(get_db)):
    """Return map fields and cached scores without loading evidence records."""
    restaurants = (
        db.query(Restaurant)
        .order_by(Restaurant.name.asc())
        .all()
    )
    return _lightweight_payloads(
        db,
        [restaurant for restaurant in restaurants if restaurant.has_valid_coordinates],
    )


@router.get("/restaurants/search", response_model=List[Dict])
def search_restaurants(
    q: str = Query(..., min_length=1, max_length=100),
    limit: int = Query(6, ge=1, le=20),
    db: Session = Depends(get_db),
):
    """Search restaurant records, including those without a mapped location."""
    normalized_query = q.strip()
    if not normalized_query:
        return []
    search_fields = (
        Restaurant.name,
        Restaurant.branch_name,
        Restaurant.address,
        Restaurant.city,
        Restaurant.aliases,
    )
    term_filters = [
        or_(*(field.ilike(f"%{term}%") for field in search_fields))
        for term in normalized_query.split()
    ]
    restaurants = (
        db.query(Restaurant)
        .filter(and_(*term_filters))
        .order_by(Restaurant.name.asc())
        .limit(limit)
        .all()
    )
    return _lightweight_payloads(db, restaurants)


def _lightweight_payloads(db: Session, restaurants: List[Restaurant]) -> List[Dict]:
    if not restaurants:
        return []
    restaurant_ids = [restaurant.id for restaurant in restaurants]
    inspections = (
        db.query(Inspection.restaurant_id, func.max(Inspection.inspection_date))
        .filter(Inspection.restaurant_id.in_(restaurant_ids))
        .group_by(Inspection.restaurant_id)
        .all()
    )
    latest_inspection = dict(inspections)
    evidence_by_restaurant = {restaurant_id: [] for restaurant_id in restaurant_ids}
    for item in (
        db.query(RiskEvidence)
        .filter(RiskEvidence.restaurant_id.in_(restaurant_ids))
        .all()
    ):
        evidence_by_restaurant[item.restaurant_id].append(item)
    refresh_rows = (
        db.query(SourceRefresh)
        .filter(SourceRefresh.restaurant_id.in_(restaurant_ids))
        .all()
    )
    successful_sources = {}
    for row in refresh_rows:
        if row.last_succeeded_at is not None:
            successful_sources[row.restaurant_id] = (
                successful_sources.get(row.restaurant_id, 0) + 1
            )

    payloads = []
    for restaurant in restaurants:
        risk = calculate_risk_from_evidence(
            evidence_by_restaurant[restaurant.id],
            restaurant.id,
        )
        score = risk["score"]
        score_basis = risk["score_basis"]
        classification, colour = _risk_style(score)
        if score_basis == "provisional":
            classification = "Provisional signal"
            colour = "slate"
        factors = risk["factors"]
        inspection_date = latest_inspection.get(restaurant.id)
        payloads.append(
            {
                "id": restaurant.id,
                "name": restaurant.name,
                "branch_name": restaurant.branch_name,
                "lat": restaurant.latitude,
                "lng": restaurant.longitude,
                "has_precise_location": (
                    restaurant.has_valid_coordinates
                    and restaurant.location_precision == "exact"
                ),
                "location_precision": restaurant.location_precision,
                "address": restaurant.address,
                "city": restaurant.city,
                "state": restaurant.state,
                "country": restaurant.country,
                "risk_score": score,
                "risk_score_basis": score_basis,
                "risk_classification": classification,
                "risk_colour": colour,
                "last_inspection_date": (
                    inspection_date.isoformat() if inspection_date else None
                ),
                "last_updated_at": (
                    restaurant.last_updated_at.isoformat()
                    if restaurant.last_updated_at
                    else None
                ),
                "freshness_status": restaurant.freshness_status,
                "risk_breakdown": factors,
                "evidence_completeness": round(
                    successful_sources.get(restaurant.id, 0) / 4, 2
                ),
            }
        )
    return payloads
