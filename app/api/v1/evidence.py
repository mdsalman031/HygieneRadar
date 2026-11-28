from typing import List

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.orm import Session

from app.api.v1.schemas import RiskEvidenceResponse
from app.db import get_db
from app.db.models import Restaurant, RiskEvidence
from app.risk import classify_evidence

router = APIRouter()


@router.get(
    "/restaurant/{restaurant_id}",
    response_model=List[RiskEvidenceResponse],
)
def list_restaurant_evidence(
    restaurant_id: int,
    db: Session = Depends(get_db),
):
    if not db.query(Restaurant.id).filter(Restaurant.id == restaurant_id).first():
        raise HTTPException(status_code=404, detail="Restaurant not found")
    evidence = (
        db.query(RiskEvidence)
        .filter(RiskEvidence.restaurant_id == restaurant_id)
        .order_by(RiskEvidence.occurred_at.desc())
        .all()
    )
    return [
        {
            "id": item.id,
            "restaurant_id": item.restaurant_id,
            "source_type": item.source_type,
            "title": item.title,
            "summary": item.summary,
            "category": item.category,
            "source_name": item.source_name,
            "source_url": item.source_url,
            "occurred_at": item.occurred_at,
            "verified": item.verified,
            "severity": item.severity,
            "confidence_score": item.confidence_score,
            "response_status": item.response_status,
            "classification": classify_evidence(evidence, item),
        }
        for item in evidence
    ]
