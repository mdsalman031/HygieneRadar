from typing import List

from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy.orm import Session

from app.api.v1.schemas import InspectionCreate, InspectionResponse
from app.db import get_db
from app.db.models import Inspection, Restaurant

router = APIRouter()


@router.post("/", response_model=InspectionResponse, status_code=status.HTTP_201_CREATED)
def create_inspection(payload: InspectionCreate, db: Session = Depends(get_db)):
    if not db.query(Restaurant).filter(Restaurant.id == payload.restaurant_id).first():
        raise HTTPException(status_code=400, detail="Invalid restaurant_id")
    if payload.severity not in {"critical", "major", "moderate", "minor"}:
        raise HTTPException(status_code=422, detail="Invalid severity")
    inspection = Inspection(**payload.dict())
    db.add(inspection)
    db.commit()
    db.refresh(inspection)
    return inspection


@router.get("/restaurant/{restaurant_id}", response_model=List[InspectionResponse])
def list_inspections(restaurant_id: int, db: Session = Depends(get_db)):
    return (
        db.query(Inspection)
        .filter(Inspection.restaurant_id == restaurant_id)
        .order_by(Inspection.inspection_date.desc())
        .all()
    )
