from typing import List

from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy.orm import Session

from app.api.v1.schemas import ReviewCreate, ReviewResponse
from app.db import get_db
from app.db.models import Restaurant, Review

router = APIRouter()


@router.post("/", response_model=ReviewResponse, status_code=status.HTTP_201_CREATED)
def create_review(payload: ReviewCreate, db: Session = Depends(get_db)):
    if not db.query(Restaurant).filter(Restaurant.id == payload.restaurant_id).first():
        raise HTTPException(status_code=400, detail="Invalid restaurant_id")
    if payload.rating < 1 or payload.rating > 5:
        raise HTTPException(status_code=422, detail="Rating must be between 1 and 5")
    review = Review(**payload.dict())
    db.add(review)
    db.commit()
    db.refresh(review)
    return review


@router.get("/restaurant/{restaurant_id}", response_model=List[ReviewResponse])
def list_reviews(restaurant_id: int, db: Session = Depends(get_db)):
    return (
        db.query(Review)
        .filter(Review.restaurant_id == restaurant_id)
        .order_by(Review.created_at.desc())
        .all()
    )
