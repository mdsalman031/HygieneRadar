from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from app.core.config import settings
from app.db import Base, SessionLocal, engine
from app.db.migrations import migrate_schema
from app.evidence_pipeline import save_risk_score_snapshot
from app.api.v1 import (
    evidence,
    inspections,
    maps,
    officials,
    owners,
    restaurants,
    reviews,
    users,
)
from app.auth.router import router as auth_router
from app.db.models import Restaurant

app = FastAPI(title=settings.PROJECT_NAME)

app.add_middleware(
    CORSMiddleware,
    allow_origins=[
        "http://localhost:5173",
        "http://127.0.0.1:5173",
        "http://localhost:5174",
        "http://127.0.0.1:5174",
    ],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

Base.metadata.create_all(bind=engine)
migrate_schema(engine)

if settings.SEED_SAMPLE_DATA:
    from app.seed_sample import seed_sample_data

    print(f"Initial restaurant data: {seed_sample_data()}")

with SessionLocal() as db:
    for (restaurant_id,) in db.query(Restaurant.id).all():
        save_risk_score_snapshot(db, restaurant_id)
    db.commit()

# Include API routers
# This router must be registered before ``restaurants/{restaurant_id}`` so that
# the literal ``/restaurants/map`` path is never parsed as an ID.
app.include_router(maps.router, prefix=settings.API_V1_STR)
app.include_router(users.router, prefix=f"{settings.API_V1_STR}/users")
app.include_router(restaurants.router, prefix=f"{settings.API_V1_STR}/restaurants")
app.include_router(evidence.router, prefix=f"{settings.API_V1_STR}/evidence")
app.include_router(inspections.router, prefix=f"{settings.API_V1_STR}/inspections")
app.include_router(reviews.router, prefix=f"{settings.API_V1_STR}/reviews")
app.include_router(owners.router, prefix=f"{settings.API_V1_STR}/owners")
app.include_router(officials.router, prefix=f"{settings.API_V1_STR}/officials")
app.include_router(auth_router, prefix=f"{settings.API_V1_STR}/auth")

@app.get("/health")
async def health_check():
    return {"status": "ok"}
