from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.orm import Session

from app.db import get_db
from app.db.models import Restaurant, User

router = APIRouter()


@router.get("/dashboard/{owner_id}")
def owner_dashboard(owner_id: int, db: Session = Depends(get_db)):
    owner = db.query(User).filter(User.id == owner_id, User.is_owner.is_(True)).first()
    if not owner:
        raise HTTPException(status_code=404, detail="Owner not found")
    restaurants = db.query(Restaurant).filter(Restaurant.owner_id == owner_id).all()
    return {"owner_id": owner.id, "restaurants": restaurants}
