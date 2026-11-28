from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.orm import Session

from app.db import get_db
from app.db.models import Inspection, User

router = APIRouter()


@router.get("/dashboard/{official_id}")
def official_dashboard(official_id: int, db: Session = Depends(get_db)):
    official = (
        db.query(User)
        .filter(User.id == official_id, User.is_official.is_(True))
        .first()
    )
    if not official:
        raise HTTPException(status_code=404, detail="Official not found")
    inspections = (
        db.query(Inspection)
        .order_by(Inspection.inspection_date.desc())
        .limit(20)
        .all()
    )
    return {"official_id": official.id, "recent_inspections": inspections}
