import unittest
from datetime import datetime, timezone

from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

from app.db.models import Base, Restaurant, RiskEvidence
from app.db.utils import calculate_risk_breakdown


class MapPayloadTests(unittest.TestCase):
    def setUp(self):
        self.engine = create_engine("sqlite:///:memory:")
        Base.metadata.create_all(bind=self.engine)
        self.session = sessionmaker(bind=self.engine)()
        self.restaurant = Restaurant(
            name="Mapped Cafe",
            address="Map Road",
            city="Hyderabad",
            state="Telangana",
            country="India",
            latitude=17.385,
            longitude=78.4867,
        )
        self.session.add(self.restaurant)
        self.session.flush()

    def tearDown(self):
        self.session.close()
        self.engine.dispose()

    def test_breakdown_uses_documented_weights_and_clips_values(self):
        breakdown = calculate_risk_breakdown(70, 100, 25, 80)
        clipped = calculate_risk_breakdown(150, -5, 0, 0)

        self.assertEqual(breakdown["risk_score"], 70.0)
        self.assertEqual(breakdown["components"], {"V": 70.0, "T": 100.0, "F": 25.0, "C": 80.0})
        self.assertEqual(clipped["components"]["V"], 100.0)
        self.assertEqual(clipped["components"]["T"], 0.0)

    def test_map_payload_matches_evidence_score_and_does_not_mark_unscored_as_low(self):
        now = datetime.now(timezone.utc).replace(tzinfo=None)
        self.session.add_all(
            [
                self._evidence("official", "food_handling", now, verified=True, severity="major"),
                self._evidence("news", "food_handling", now, confidence_score=80),
                self._evidence("public_report", "food_handling", now, verified=True),
            ]
        )
        self.session.commit()

        payload = self.restaurant.map_payload

        self.assertEqual(payload["risk_score"], 70.0)
        self.assertEqual(payload["risk_classification"], "Elevated")
        self.assertEqual(payload["risk_breakdown"], {"V": 70.0, "T": 100.0, "F": 25.0, "C": 80.0})

        self.session.query(RiskEvidence).delete()
        self.session.commit()
        self.session.expire(self.restaurant, ["evidence_records"])
        unscored = self.restaurant.map_payload
        self.assertIsNone(unscored["risk_score"])
        self.assertEqual(unscored["risk_classification"], "Unscored")

    def test_map_payload_exposes_provisional_signals_separately_from_official_scores(self):
        self.session.add(
            self._evidence(
                "public_report",
                "cleanliness",
                datetime.now(timezone.utc).replace(tzinfo=None),
                confidence_score=40,
            )
        )
        self.session.commit()

        payload = self.restaurant.map_payload

        self.assertEqual(payload["risk_score"], 33.5)
        self.assertEqual(payload["risk_score_basis"], "provisional")
        self.assertEqual(payload["risk_classification"], "Provisional signal")
        self.assertEqual(payload["risk_colour"], "slate")

    def _evidence(self, source_type, category, occurred_at, **kwargs):
        return RiskEvidence(
            restaurant_id=self.restaurant.id,
            source_type=source_type,
            title=f"{source_type} map evidence",
            summary="Evidence used to test the map payload.",
            category=category,
            source_name="Map payload test",
            occurred_at=occurred_at,
            **kwargs,
        )


if __name__ == "__main__":
    unittest.main()
