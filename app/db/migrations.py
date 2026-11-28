from collections import Counter

from sqlalchemy import inspect, text

from app.db.identity import restaurant_identity_key


_COLUMN_MIGRATIONS = {
    "restaurants": {
        "location_precision": "VARCHAR(16) NOT NULL DEFAULT 'unknown'",
        "branch_name": "VARCHAR(160)",
        "aliases": "TEXT NOT NULL DEFAULT '[]'",
        "identity_key": "VARCHAR(64)",
        "updated_at": "TIMESTAMP",
        "last_updated_at": "TIMESTAMP",
        "freshness_status": "VARCHAR(16) NOT NULL DEFAULT 'unavailable'",
    },
    "risk_evidence": {
        "published_at": "TIMESTAMP",
        "incident_at": "TIMESTAMP",
        "branch_name": "VARCHAR(160)",
        "original_text": "TEXT",
        "evidence_status": "VARCHAR(32) NOT NULL DEFAULT 'UNKNOWN'",
        "matching_confidence": "INTEGER",
        "dedupe_key": "VARCHAR(64)",
        "incident_key": "VARCHAR(64)",
        "corroborating_urls": "TEXT",
        "corroborating_evidence_ids": "TEXT",
        "corrective_action": "TEXT",
        "corrective_action_status": "VARCHAR(40)",
        "retrieved_at": "TIMESTAMP",
    },
}


def migrate_schema(engine) -> None:
    inspector = inspect(engine)
    tables = set(inspector.get_table_names())
    with engine.begin() as connection:
        for table, columns in _COLUMN_MIGRATIONS.items():
            if table not in tables:
                continue
            present = {column["name"] for column in inspect(connection).get_columns(table)}
            for name, declaration in columns.items():
                if name not in present:
                    connection.execute(
                        text(f"ALTER TABLE {table} ADD COLUMN {name} {declaration}")
                    )

    if "restaurants" in tables:
        _backfill_restaurant_identity_keys(engine)
        with engine.begin() as connection:
            connection.execute(
                text(
                    "CREATE UNIQUE INDEX IF NOT EXISTS "
                    "uq_restaurants_identity_key ON restaurants (identity_key)"
                )
            )
    if "risk_evidence" in tables:
        with engine.begin() as connection:
            connection.execute(
                text(
                    "CREATE UNIQUE INDEX IF NOT EXISTS "
                    "uq_risk_evidence_restaurant_dedupe "
                    "ON risk_evidence (restaurant_id, dedupe_key)"
                )
            )


def _backfill_restaurant_identity_keys(engine) -> None:
    with engine.begin() as connection:
        rows = connection.execute(
            text(
                "SELECT id, name, address, city, state, country, branch_name "
                "FROM restaurants ORDER BY id"
            )
        ).mappings().all()
        candidates = {
            row["id"]: (
                restaurant_identity_key(
                    row["name"],
                    row["address"],
                    row["city"],
                    row["branch_name"] or "",
                    row["state"],
                    row["country"],
                )
            )
            for row in rows
        }
        counts = Counter(candidates.values())
        for restaurant_id, identity_key in candidates.items():
            connection.execute(
                text("UPDATE restaurants SET identity_key = :identity_key WHERE id = :id"),
                {
                    "id": restaurant_id,
                    "identity_key": identity_key if counts[identity_key] == 1 else None,
                },
            )
