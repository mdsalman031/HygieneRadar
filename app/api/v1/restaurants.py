import json
from typing import List, Optional

from fastapi import APIRouter, BackgroundTasks, Depends, HTTPException, Query, Response, status
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.api.v1.schemas import (
    RefreshRequest,
    RestaurantCreate,
    RestaurantReportResponse,
    RestaurantResponse,
    RiskSummaryResponse,
)
from app.db import get_db
from app.db.identity import restaurant_identity_key
from app.db.models import Restaurant, RiskEvidence, RiskScoreHistory
from app.evidence_pipeline import (
    queue_stale_sources,
    refresh_sources,
    save_risk_score_snapshot,
    source_statuses,
)
from app.risk import WEIGHTS, calculate_risk, classify_evidence

router = APIRouter()


@router.post("/", response_model=RestaurantResponse, status_code=status.HTTP_201_CREATED)
def create_restaurant(
    payload: RestaurantCreate,
    response: Response,
    db: Session = Depends(get_db),
):
    restaurant, created = _get_or_create_restaurant(payload, db)
    if not created:
        response.status_code = status.HTTP_200_OK
    return _restaurant_response(restaurant, db)


@router.post("/resolve", response_model=RestaurantReportResponse)
def resolve_restaurant(
    payload: RestaurantCreate,
    background_tasks: BackgroundTasks,
    db: Session = Depends(get_db),
):
    restaurant, _ = _get_or_create_restaurant(payload, db)
    return _report_with_refresh(restaurant, db, background_tasks)


@router.get("/", response_model=List[RestaurantResponse])
def list_restaurants(
    skip: int = 0,
    limit: int = 20,
    cuisine: Optional[str] = Query(None),
    city: Optional[str] = Query(None),
    db: Session = Depends(get_db),
):
    query = db.query(Restaurant)
    if cuisine:
        query = query.filter(Restaurant.cuisine.ilike(f"%{cuisine}%"))
    if city:
        query = query.filter(Restaurant.city.ilike(f"%{city}%"))
    return [
        _restaurant_response(restaurant, db)
        for restaurant in query.offset(skip).limit(limit).all()
    ]


@router.get("/{restaurant_id}/report", response_model=RestaurantReportResponse)
def get_restaurant_report(
    restaurant_id: int,
    background_tasks: BackgroundTasks,
    db: Session = Depends(get_db),
):
    restaurant = _get_restaurant(restaurant_id, db)
    return _report_with_refresh(restaurant, db, background_tasks)


@router.post("/{restaurant_id}/refresh")
def refresh_restaurant(
    restaurant_id: int,
    background_tasks: BackgroundTasks,
    payload: RefreshRequest = RefreshRequest(),
    db: Session = Depends(get_db),
):
    _get_restaurant(restaurant_id, db)
    selected = queue_stale_sources(
        db,
        restaurant_id,
        requested_sources=payload.sources,
        force=payload.force,
    )
    if selected:
        background_tasks.add_task(refresh_sources, restaurant_id, selected)
    return {
        "restaurant_id": restaurant_id,
        "queued_sources": selected,
        "sources": source_statuses(db, restaurant_id),
    }


@router.get("/{restaurant_id}/refresh-status")
def get_refresh_status(restaurant_id: int, db: Session = Depends(get_db)):
    _get_restaurant(restaurant_id, db)
    sources = source_statuses(db, restaurant_id)
    failed = [item["source_type"] for item in sources if item["retrieval_status"] == "failed"]
    completed = [
        item["source_type"] for item in sources
        if item["retrieval_status"] == "succeeded"
    ]
    processing = [
        item["source_type"] for item in sources
        if item["freshness_status"] == "processing"
    ]
    if processing:
        overall = "processing"
    elif failed:
        overall = "partial_failure" if completed else "failed"
    elif all(item["freshness_status"] == "fresh" for item in sources):
        overall = "fresh"
    elif all(item["retrieval_status"] == "never" for item in sources):
        overall = "idle"
    else:
        overall = "stale"
    return {
        "restaurant_id": restaurant_id,
        "overall_status": overall,
        "sources": sources,
        "sources_processing": processing,
        "sources_completed": completed,
        "sources_failed": failed,
        "refresh_timestamp": max(
            (item["last_attempted_at"] for item in sources if item["last_attempted_at"]),
            default=None,
        ),
    }


@router.get("/{restaurant_id}", response_model=RestaurantResponse)
def get_restaurant(restaurant_id: int, db: Session = Depends(get_db)):
    return _restaurant_response(_get_restaurant(restaurant_id, db), db)


@router.get("/{restaurant_id}/risk", response_model=RiskSummaryResponse)
def get_restaurant_risk(restaurant_id: int, db: Session = Depends(get_db)):
    _get_restaurant(restaurant_id, db)
    save_risk_score_snapshot(db, restaurant_id)
    db.commit()
    return _risk_summary(db, restaurant_id)


def _report_with_refresh(
    restaurant: Restaurant,
    db: Session,
    background_tasks: BackgroundTasks,
):
    save_risk_score_snapshot(db, restaurant.id)
    db.commit()
    queued_sources = queue_stale_sources(db, restaurant.id)
    if queued_sources:
        background_tasks.add_task(refresh_sources, restaurant.id, queued_sources)
    sources = source_statuses(db, restaurant.id)
    evidence = (
        db.query(RiskEvidence)
        .filter(RiskEvidence.restaurant_id == restaurant.id)
        .order_by(RiskEvidence.occurred_at.desc(), RiskEvidence.id.desc())
        .all()
    )
    return {
        "restaurant": _restaurant_response(restaurant, db),
        "evidence": [
            {
                **{
                    column.name: getattr(item, column.name)
                    for column in RiskEvidence.__table__.columns
                    if column.name != "restaurant_id"
                },
                "restaurant_id": item.restaurant_id,
                "classification": classify_evidence(evidence, item),
            }
            for item in evidence
        ],
        "risk_summary": _risk_summary(db, restaurant.id),
        "sources": sources,
        "last_updated_at": restaurant.last_updated_at,
        "refresh_queued": queued_sources,
        "evidence_completeness": round(
            sum(item["last_succeeded_at"] is not None for item in sources) / 4,
            2,
        ),
    }


def _risk_summary(db: Session, restaurant_id: int):
    history = (
        db.query(RiskScoreHistory)
        .filter(RiskScoreHistory.restaurant_id == restaurant_id)
        .order_by(RiskScoreHistory.calculated_at.desc(), RiskScoreHistory.id.desc())
        .first()
    )
    if history is None:
        return calculate_risk(db, restaurant_id)

    current_risk = calculate_risk(db, restaurant_id)
    factors = json.loads(history.factor_values)
    counts = {
        source_type: db.query(RiskEvidence.id)
        .filter(
            RiskEvidence.restaurant_id == restaurant_id,
            RiskEvidence.source_type == source_type,
        )
        .count()
        for source_type in ("official", "news", "public_report", "business_response")
    }
    return {
        "restaurant_id": restaurant_id,
        "score": history.risk_score,
        "score_basis": current_risk["score_basis"],
        "factors": factors,
        "contributions": {
            factor: round(factors[factor] * weight, 1)
            for factor, weight in WEIGHTS.items()
        },
        "evidence_counts": counts,
        "contributing_evidence_ids": json.loads(history.evidence_ids),
        "notes": current_risk["notes"],
    }


def _get_or_create_restaurant(payload: RestaurantCreate, db: Session):
    identity_key = restaurant_identity_key(
        payload.name,
        payload.address,
        payload.city,
        payload.branch_name or "",
        payload.state,
        payload.country,
    )
    existing = (
        db.query(Restaurant)
        .filter(Restaurant.identity_key == identity_key)
        .first()
    )
    if existing is not None:
        return existing, False
    same_city = (
        db.query(Restaurant)
        .filter(Restaurant.city.ilike(payload.city))
        .all()
    )
    existing = next(
        (
            restaurant
            for restaurant in same_city
            if restaurant_identity_key(
                restaurant.name,
                restaurant.address,
                restaurant.city,
                restaurant.branch_name or "",
                restaurant.state,
                restaurant.country,
            )
            == identity_key
        ),
        None,
    )
    if existing is not None:
        if existing.identity_key is None:
            existing.identity_key = identity_key
            try:
                db.commit()
            except IntegrityError:
                db.rollback()
                existing = (
                    db.query(Restaurant)
                    .filter(Restaurant.identity_key == identity_key)
                    .first()
                )
                if existing is None:
                    raise
        return existing, False

    restaurant = Restaurant(
        **{
            key: value
            for key, value in payload.model_dump().items()
            if key != "aliases"
        },
        aliases=json.dumps(payload.aliases),
        identity_key=identity_key,
    )
    db.add(restaurant)
    try:
        db.commit()
    except IntegrityError:
        db.rollback()
        existing = (
            db.query(Restaurant)
            .filter(Restaurant.identity_key == identity_key)
            .first()
        )
        if existing is None:
            raise
        return existing, False
    db.refresh(restaurant)
    return restaurant, True


def _get_restaurant(restaurant_id: int, db: Session) -> Restaurant:
    restaurant = db.query(Restaurant).filter(Restaurant.id == restaurant_id).first()
    if restaurant is None:
        raise HTTPException(status_code=404, detail="Restaurant not found")
    return restaurant


def _restaurant_response(restaurant: Restaurant, db: Session):
    response = RestaurantResponse.model_validate(restaurant).model_dump()
    history = (
        db.query(RiskScoreHistory)
        .filter(RiskScoreHistory.restaurant_id == restaurant.id)
        .order_by(RiskScoreHistory.calculated_at.desc(), RiskScoreHistory.id.desc())
        .first()
    )
    current_risk = calculate_risk(db, restaurant.id)
    if history is not None:
        response["risk_score"] = history.risk_score
        response["risk_factors"] = json.loads(history.factor_values)
        response["risk_score_basis"] = current_risk["score_basis"]
    else:
        response["risk_score"] = current_risk["score"]
        response["risk_factors"] = current_risk["factors"]
        response["risk_score_basis"] = current_risk["score_basis"]
    return response
