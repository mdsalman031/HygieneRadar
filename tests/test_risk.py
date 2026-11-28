import unittest
from datetime import datetime, timezone

from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

from app.db.models import Base, Restaurant, RiskEvidence
from app.risk import calculate_risk, classify_evidence


class RiskCalculationTests(unittest.TestCase):
    def setUp(self):
        self.engine = create_engine("sqlite:///:memory:")
        Base.metadata.create_all(bind=self.engine)
        self.session = sessionmaker(bind=self.engine)()
        self.restaurant = Restaurant(
            name="Risk Test Cafe",
            address="Test Road",
            city="Test City",
            state="Test State",
            country="Test Country",
            created_at=self._utcnow(),
        )
        self.session.add(self.restaurant)
        self.session.commit()

    def tearDown(self):
        self.session.close()
        self.engine.dispose()

    def test_score_uses_documented_factor_weights(self):
        self.session.add_all(
            [
                self._evidence(
                    "official",
                    "food_handling",
                    verified=True,
                    severity="major",
                ),
                self._evidence(
                    "news",
                    "food_handling",
                    confidence_score=80,
                ),
                self._evidence(
                    "public_report",
                    "food_handling",
                    verified=True,
                ),
            ]
        )
        self.session.commit()

        result = calculate_risk(self.session, self.restaurant.id)

        self.assertEqual(result["factors"], {"V": 70.0, "T": 100.0, "F": 25.0, "C": 80.0})
        self.assertEqual(result["contributions"], {"V": 28.0, "T": 25.0, "F": 5.0, "C": 12.0})
        self.assertEqual(result["score"], 70.0)
        self.assertEqual(result["score_basis"], "official")

    def test_repeated_same_category_signals_do_not_inflate_corroboration(self):
        self.session.add_all(
            [
                self._evidence(
                    "official",
                    "pest_activity",
                    verified=True,
                    severity="minor",
                ),
                self._evidence("news", "pest_activity", confidence_score=72),
                self._evidence("news", "pest_activity", confidence_score=72),
                self._evidence(
                    "public_report",
                    "pest_activity",
                    verified=True,
                ),
            ]
        )
        self.session.commit()

        result = calculate_risk(self.session, self.restaurant.id)

        self.assertEqual(result["factors"]["C"], 72.0)

    def test_official_score_uses_independent_matching_news_publishers(self):
        now = self._utcnow()
        official = self._evidence(
            "official",
            "food_safety_enforcement",
            verified=True,
            severity="major",
            occurred_at=now,
        )
        first_news = self._evidence(
            "news",
            "food_safety_enforcement",
            confidence_score=60,
            source_name="The Hindu",
            source_url="https://thehindu.com/hyderabad/report",
            published_at=now,
        )
        second_news = self._evidence(
            "news",
            "food_safety_enforcement",
            confidence_score=60,
            source_name="The South First",
            source_url="https://thesouthfirst.com/hyderabad/report",
            published_at=now,
        )
        self.session.add_all([official, first_news, second_news])
        self.session.commit()

        result = calculate_risk(self.session, self.restaurant.id)

        self.assertEqual(result["score_basis"], "official")
        self.assertEqual(result["factors"]["C"], 50.0)
        self.assertEqual(result["contributing_evidence_ids"], [1, 2, 3])
        self.assertEqual(
            classify_evidence([official, first_news, second_news], first_news),
            "Corroborated signal",
        )

    def test_multiple_records_for_one_incident_count_as_one_official_finding(self):
        self.session.add_all(
            [
                RiskEvidence(
                    restaurant_id=self.restaurant.id,
                    source_type="official",
                    title="Primary official finding",
                    summary="Major pest violation.",
                    category="pest_activity",
                    source_name="FSSAI",
                    occurred_at=self._utcnow(),
                    verified=True,
                    severity="major",
                    incident_key="same-incident",
                ),
                RiskEvidence(
                    restaurant_id=self.restaurant.id,
                    source_type="official",
                    title="Duplicate official notice",
                    summary="Same incident from another document.",
                    category="pest_activity",
                    source_name="FSSAI",
                    occurred_at=self._utcnow(),
                    verified=True,
                    severity="minor",
                    incident_key="same-incident",
                ),
            ]
        )
        self.session.commit()

        result = calculate_risk(self.session, self.restaurant.id)

        self.assertEqual(result["factors"]["F"], 25.0)
        self.assertEqual(result["factors"]["V"], 70.0)

    def test_public_signal_gets_a_clearly_provisional_score(self):
        self.session.add(
            self._evidence(
                "public_report",
                "food_handling",
                confidence_score=40,
            )
        )
        self.session.commit()

        result = calculate_risk(self.session, self.restaurant.id)

        self.assertEqual(result["score"], 33.5)
        self.assertEqual(result["score_basis"], "provisional")
        self.assertEqual(result["factors"], {"V": 40.0, "T": 50.0, "F": 25.0, "C": 0.0})
        self.assertEqual(result["contributing_evidence_ids"], [1])

    def test_independent_news_sources_corroborate_without_inflating_incident_count(self):
        now = self._utcnow()
        self.session.add_all(
            [
                self._evidence(
                    "news",
                    "food_safety_enforcement",
                    incident_key="same-inspection",
                    confidence_score=60,
                    source_name="The Hindu",
                    source_url="https://thehindu.com/hyderabad/report",
                    published_at=now,
                    incident_at=now,
                ),
                self._evidence(
                    "news",
                    "food_safety_enforcement",
                    incident_key="same-inspection",
                    confidence_score=60,
                    source_name="The South First",
                    source_url="https://thesouthfirst.com/hyderabad/report",
                    published_at=now,
                    incident_at=now,
                ),
            ]
        )
        self.session.commit()

        result = calculate_risk(self.session, self.restaurant.id)

        self.assertEqual(result["score_basis"], "provisional")
        self.assertEqual(result["factors"], {"V": 60.0, "T": 100.0, "F": 25.0, "C": 50.0})
        self.assertEqual(result["score"], 61.5)
        self.assertEqual(sum(result["contributions"].values()), 61.5)

    def test_score_is_unavailable_without_eligible_signal_evidence(self):
        self.session.add(
            self._evidence(
                "public_report",
                "food_handling",
                verified=True,
            )
        )
        self.session.add(
            self._evidence(
                "business_response",
                "food_handling",
                confidence_score=100,
            )
        )
        self.session.commit()

        result = calculate_risk(self.session, self.restaurant.id)

        self.assertIsNone(result["score"])
        self.assertEqual(result["score_basis"], "unavailable")

    def _evidence(
        self,
        source_type,
        category,
        verified=False,
        severity=None,
        confidence_score=None,
        **kwargs,
    ):
        source_name = kwargs.pop("source_name", f"Test {source_type}")
        occurred_at = kwargs.pop("occurred_at", self._utcnow())
        return RiskEvidence(
            restaurant_id=self.restaurant.id,
            source_type=source_type,
            title=f"{source_type} sample",
            summary="Synthetic test evidence.",
            category=category,
            source_name=source_name,
            occurred_at=occurred_at,
            verified=verified,
            severity=severity,
            confidence_score=confidence_score,
            **kwargs,
        )

    @staticmethod
    def _utcnow():
        return datetime.now(timezone.utc).replace(tzinfo=None)


if __name__ == "__main__":
    unittest.main()
