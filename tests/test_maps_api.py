import unittest
from datetime import datetime, timezone

from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

from app.api.v1.maps import get_restaurants_for_map, search_restaurants
from app.db.models import Base, Restaurant, RiskEvidence, RiskScoreHistory


class RestaurantMapApiTests(unittest.TestCase):
    def setUp(self):
        self.engine = create_engine("sqlite:///:memory:")
        Base.metadata.create_all(bind=self.engine)
        self.session = sessionmaker(bind=self.engine)()
        self.session.add_all(
            [
                Restaurant(
                    name="Mapped Cafe",
                    address="Map Road",
                    city="Hyderabad",
                    state="Telangana",
                    country="India",
                    latitude=17.385,
                    longitude=78.4867,
                    location_precision="exact",
                ),
                Restaurant(
                    name="Unlocated Cafe",
                    address="Cafe Street",
                    city="Hyderabad",
                    state="Telangana",
                    country="India",
                ),
                Restaurant(
                    name="Invalid Location",
                    address="Outside range",
                    city="Hyderabad",
                    state="Telangana",
                    country="India",
                    latitude=100,
                    longitude=78,
                ),
            ]
        )
        self.session.commit()

    def tearDown(self):
        self.session.close()
        self.engine.dispose()

    def test_map_endpoint_payload_excludes_missing_or_invalid_coordinates(self):
        result = get_restaurants_for_map(self.session)

        self.assertEqual([item["name"] for item in result], ["Mapped Cafe"])
        self.assertTrue(result[0]["has_precise_location"])

    def test_search_includes_restaurants_without_coordinates(self):
        result = search_restaurants(q="unlocated", limit=6, db=self.session)

        self.assertEqual([item["name"] for item in result], ["Unlocated Cafe"])
        self.assertFalse(result[0]["has_precise_location"])

    def test_search_returns_a_provisional_score_when_only_public_signal_exists(self):
        restaurant = self.session.query(Restaurant).filter_by(
            name="Unlocated Cafe"
        ).one()
        self.session.add(
            RiskEvidence(
                restaurant_id=restaurant.id,
                source_type="public_report",
                title="Public cleanliness report",
                summary="A reviewer described cleanliness concerns.",
                category="cleanliness",
                source_name="Example reviews",
                occurred_at=datetime.now(timezone.utc).replace(tzinfo=None),
                confidence_score=40,
            )
        )
        self.session.commit()

        result = search_restaurants(q="unlocated", limit=6, db=self.session)

        self.assertEqual(result[0]["risk_score"], 33.5)
        self.assertEqual(result[0]["risk_score_basis"], "provisional")

    def test_search_uses_current_evidence_when_older_score_snapshot_is_stale(self):
        restaurant = self.session.query(Restaurant).filter_by(
            name="Unlocated Cafe"
        ).one()
        self.session.add(
            RiskEvidence(
                restaurant_id=restaurant.id,
                source_type="public_report",
                title="Public cleanliness report",
                summary="A reviewer described cleanliness concerns.",
                category="cleanliness",
                source_name="Example reviews",
                occurred_at=datetime.now(timezone.utc).replace(tzinfo=None),
                confidence_score=40,
            )
        )
        self.session.add(
            RiskScoreHistory(
                restaurant_id=restaurant.id,
                risk_score=None,
                factor_values="{}",
                evidence_ids="[]",
                evidence_fingerprint="old-model-version",
                explanation="An earlier snapshot had no eligible evidence.",
                calculated_at=datetime.now(timezone.utc).replace(tzinfo=None),
            )
        )
        self.session.commit()

        result = search_restaurants(q="unlocated", limit=6, db=self.session)

        self.assertEqual(result[0]["risk_score"], 33.5)
        self.assertEqual(result[0]["risk_score_basis"], "provisional")


if __name__ == "__main__":
    unittest.main()
