import json
import unittest
from datetime import datetime, timedelta, timezone
from unittest.mock import patch

from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

from app.core.config import settings
from app.db.models import Base, Restaurant, RiskEvidence, RiskScoreHistory, SourceRefresh
from app.evidence_pipeline import (
    EvidenceSourceError,
    normalize_candidate,
    queue_stale_sources,
    refresh_sources,
    save_risk_score_snapshot,
)


class FakeProvider:
    def __init__(self, results=None, failures=None):
        self.results = results or {}
        self.failures = failures or set()
        self.calls = []

    def search(self, restaurant, source_type):
        self.calls.append(source_type)
        if source_type in self.failures:
            raise EvidenceSourceError("source temporarily unavailable")
        return self.results.get(source_type, [])


class EvidencePipelineTests(unittest.TestCase):
    def setUp(self):
        self.engine = create_engine("sqlite:///:memory:")
        Base.metadata.create_all(bind=self.engine)
        self.session_factory = sessionmaker(
            bind=self.engine,
            autoflush=False,
            expire_on_commit=False,
        )
        self.db = self.session_factory()
        self.restaurant = Restaurant(
            name="Cafe Bahar",
            branch_name="Himayatnagar",
            address="Himayatnagar",
            city="Hyderabad",
            state="Telangana",
            country="India",
            aliases=json.dumps(["Cafe Bahar Hyderabad"]),
        )
        self.db.add(self.restaurant)
        self.db.commit()

    def tearDown(self):
        self.db.close()
        self.engine.dispose()

    def test_only_stale_source_is_queued(self):
        now = datetime.now(timezone.utc).replace(tzinfo=None)
        self.db.add_all(
            [
                SourceRefresh(
                    restaurant_id=self.restaurant.id,
                    source_type=source_type,
                    retrieval_status="succeeded",
                    last_succeeded_at=now - timedelta(days=age),
                )
                for source_type, age in (
                    ("official", 2),
                    ("news", 2),
                    ("public_report", 4),
                    ("business_response", 2),
                )
            ]
        )
        self.db.commit()

        queued = queue_stale_sources(self.db, self.restaurant.id)

        self.assertEqual(queued, ["public_report"])

    def test_fresh_sources_are_not_queued_twice(self):
        provider = FakeProvider()
        with patch("app.evidence_pipeline.SessionLocal", self.session_factory):
            refresh_sources(
                self.restaurant.id,
                ["official", "news", "public_report", "business_response"],
                provider,
            )

        queued = queue_stale_sources(self.db, self.restaurant.id)

        self.assertEqual(queued, [])
        self.assertEqual(
            provider.calls,
            ["official", "news", "public_report", "business_response"],
        )

    def test_initial_four_source_collection_persists_evidence_and_deterministic_score(self):
        provider = FakeProvider(
            results={
                "official": [
                    {
                        "title": "Cafe Bahar Himayatnagar inspection",
                        "url": "https://fssai.gov.in/records/cafe-bahar",
                        "raw_content": (
                            "An inspection at Cafe Bahar, Himayatnagar on 2026-05-10 "
                            "documented pest activity and a major violation."
                        ),
                        "published_date": "2026-05-12T00:00:00Z",
                    }
                ],
                "news": [
                    {
                        "title": "Cafe Bahar Himayatnagar pest activity reported",
                        "url": "https://thehindu.com/hyderabad/cafe-bahar",
                        "raw_content": (
                            "The Hindu reported rodent activity in Cafe Bahar's "
                            "Himayatnagar kitchen after an inspection on 2026-05-10."
                        ),
                        "published_date": "2026-05-13T00:00:00Z",
                    }
                ],
                "public_report": [
                    {
                        "title": "Cafe Bahar Himayatnagar pest complaint",
                        "url": "https://reddit.com/r/hyderabad/cafe-bahar",
                        "raw_content": (
                            "I noticed pests near the food preparation area at "
                            "Cafe Bahar Himayatnagar on 2026-05-10."
                        ),
                        "published_date": "2026-05-14T00:00:00Z",
                    }
                ],
                "business_response": [
                    {
                        "title": "Cafe Bahar Himayatnagar response",
                        "url": "https://cafebahar.in/response",
                        "raw_content": (
                            "Cafe Bahar in Himayatnagar says we have cleaned "
                            "the kitchen after the report."
                        ),
                        "published_date": "2026-05-15T00:00:00Z",
                    }
                ],
            }
        )
        with patch("app.evidence_pipeline.SessionLocal", self.session_factory):
            refresh_sources(
                self.restaurant.id,
                ["official", "news", "public_report", "business_response"],
                provider,
            )

        evidence = self.db.query(RiskEvidence).filter_by(
            restaurant_id=self.restaurant.id
        ).all()
        history = self.db.query(RiskScoreHistory).one()
        statuses = {
            row.source_type: row.retrieval_status
            for row in self.db.query(SourceRefresh).filter_by(
                restaurant_id=self.restaurant.id
            )
        }
        self.assertEqual(len(evidence), 4)
        self.assertEqual(set(statuses.values()), {"succeeded"})
        self.assertEqual(
            {item.evidence_status for item in evidence},
            {"OFFICIAL_VERIFIED", "CORROBORATED", "RESTAURANT_REPORTED"},
        )
        self.assertIsNotNone(history.risk_score)
        self.assertEqual(json.loads(history.factor_values)["C"], 60.0)
        self.assertEqual(len(provider.calls), 4)

    def test_failed_refresh_preserves_existing_evidence_and_records_error(self):
        old_record = RiskEvidence(
            restaurant_id=self.restaurant.id,
            source_type="official",
            title="Existing official finding",
            summary="Previously saved record.",
            source_name="FSSAI",
            source_url="https://fssai.gov.in/records/old",
            occurred_at=datetime(2026, 1, 1),
            verified=True,
            severity="major",
        )
        self.db.add(old_record)
        self.db.add(
            SourceRefresh(
                restaurant_id=self.restaurant.id,
                source_type="official",
                retrieval_status="queued",
                last_attempted_at=datetime.now(timezone.utc).replace(tzinfo=None),
            )
        )
        self.db.commit()

        with patch("app.evidence_pipeline.SessionLocal", self.session_factory):
            refresh_sources(
                self.restaurant.id,
                ["official"],
                FakeProvider(failures={"official"}),
            )

        self.db.expire_all()
        retained = self.db.query(RiskEvidence).filter_by(id=old_record.id).one()
        source = self.db.query(SourceRefresh).filter_by(
            restaurant_id=self.restaurant.id,
            source_type="official",
        ).one()
        self.assertEqual(retained.summary, "Previously saved record.")
        self.assertEqual(source.retrieval_status, "failed")
        self.assertIn("temporarily unavailable", source.error_detail)

    def test_same_incident_keeps_one_record_and_retains_second_source_url(self):
        shared_text = (
            "Cafe Bahar in Himayatnagar reported pest activity on 2026-05-10."
        )
        provider = FakeProvider(
            results={
                "news": [
                    {
                        "title": "Cafe Bahar pest activity reported",
                        "url": "https://thehindu.com/hyderabad/cafe-bahar-1",
                        "raw_content": shared_text,
                        "published_date": "2026-05-12T00:00:00Z",
                    },
                    {
                        "title": "Cafe Bahar pest activity report",
                        "url": "https://ndtv.com/hyderabad/cafe-bahar-2",
                        "raw_content": shared_text,
                        "published_date": "2026-05-13T00:00:00Z",
                    },
                ]
            }
        )
        with patch("app.evidence_pipeline.SessionLocal", self.session_factory):
            refresh_sources(self.restaurant.id, ["news"], provider)

        records = self.db.query(RiskEvidence).filter(
            RiskEvidence.restaurant_id == self.restaurant.id,
            RiskEvidence.source_type == "news",
        ).all()
        self.assertEqual(len(records), 1)
        self.assertIn(
            "https://ndtv.com/hyderabad/cafe-bahar-2",
            json.loads(records[0].corroborating_urls),
        )
        self.assertFalse(records[0].verified)

    def test_branch_mismatch_is_not_assigned_to_the_restaurant(self):
        candidate = normalize_candidate(
            self.restaurant,
            "news",
            {
                "title": "Cafe Bahar pest activity in Banjara Hills",
                "url": "https://thehindu.com/hyderabad/cafe-bahar",
                "raw_content": (
                    "Cafe Bahar in Banjara Hills had a pest infestation."
                ),
            },
        )

        self.assertIsNone(candidate)

    def test_city_level_food_safety_enforcement_report_is_kept_as_provisional(self):
        candidate = normalize_candidate(
            self.restaurant,
            "news",
            {
                "title": "Cafe Bahar among Hyderabad restaurants with licence suspended",
                "url": "https://thehindu.com/hyderabad/cafe-bahar-licence",
                "raw_content": (
                    "Food safety authorities suspended the licence after an "
                    "inspection in Hyderabad."
                ),
                "published_date": "2026-10-31T00:00:00Z",
            },
        )

        self.assertIsNotNone(candidate)
        self.assertEqual(candidate["category"], "food_safety_enforcement")
        self.assertEqual(candidate["matching_confidence"], 65)
        self.assertEqual(candidate["confidence_score"], 45)
        self.assertEqual(candidate["branch_name"], "Branch not specified in source")
        self.assertFalse(candidate["verified"])
        self.assertIsNone(candidate["severity"])

    def test_official_severity_is_not_inferred_when_source_does_not_state_it(self):
        candidate = normalize_candidate(
            self.restaurant,
            "official",
            {
                "title": "Cafe Bahar inspection in Himayatnagar",
                "url": "https://fssai.gov.in/reports/cafe-bahar",
                "raw_content": (
                    "Cafe Bahar Himayatnagar inspection observed pest activity."
                ),
            },
        )

        self.assertIsNotNone(candidate)
        self.assertTrue(candidate["verified"])
        self.assertIsNone(candidate["severity"])

    def test_score_history_is_persisted_only_when_score_inputs_change(self):
        self.db.add(
            RiskEvidence(
                restaurant_id=self.restaurant.id,
                source_type="official",
                title="Official major violation",
                summary="Official record describing a major violation.",
                category="food_handling",
                source_name="FSSAI",
                source_url="https://fssai.gov.in/records/one",
                occurred_at=datetime.now(timezone.utc).replace(tzinfo=None),
                verified=True,
                severity="major",
            )
        )
        self.db.commit()

        first = save_risk_score_snapshot(self.db, self.restaurant.id)
        self.db.commit()
        repeated = save_risk_score_snapshot(self.db, self.restaurant.id)
        self.db.commit()
        self.assertEqual(first.id, repeated.id)
        self.assertEqual(self.db.query(RiskScoreHistory).count(), 1)
        self.assertIsNotNone(first.risk_score)

        self.db.add(
            RiskEvidence(
                restaurant_id=self.restaurant.id,
                source_type="official",
                title="Second official finding",
                summary="A distinct inspection finding.",
                category="pest_activity",
                source_name="FSSAI",
                source_url="https://fssai.gov.in/records/two",
                occurred_at=datetime.now(timezone.utc).replace(tzinfo=None),
                verified=True,
                severity="minor",
                incident_key="second-incident",
            )
        )
        self.db.commit()
        save_risk_score_snapshot(self.db, self.restaurant.id)
        self.db.commit()
        self.assertEqual(self.db.query(RiskScoreHistory).count(), 2)


if __name__ == "__main__":
    unittest.main()
