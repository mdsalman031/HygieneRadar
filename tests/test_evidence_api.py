import unittest
from datetime import datetime, timedelta, timezone

from fastapi import BackgroundTasks
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

from app.api.v1.maps import search_restaurants
from app.api.v1.restaurants import _get_or_create_restaurant, get_restaurant_report
from app.api.v1.schemas import RestaurantCreate, RestaurantReportResponse
from app.db.models import Base, Restaurant, SourceRefresh


class EvidenceApiTests(unittest.TestCase):
    def setUp(self):
        self.engine = create_engine("sqlite:///:memory:")
        Base.metadata.create_all(bind=self.engine)
        self.session = sessionmaker(bind=self.engine, expire_on_commit=False)()
        self.restaurant = Restaurant(
            name="Branch Search Cafe",
            branch_name="Himayatnagar",
            address="Himayatnagar",
            city="Hyderabad",
            state="Telangana",
            country="India",
            aliases='["BSC Hyderabad"]',
        )
        self.session.add(self.restaurant)
        self.session.commit()

    def tearDown(self):
        self.session.close()
        self.engine.dispose()

    def test_autocomplete_matches_alias_and_branch_without_queuing_extraction(self):
        result = search_restaurants(
            q="BSC",
            limit=6,
            db=self.session,
        )

        self.assertEqual([item["name"] for item in result], ["Branch Search Cafe"])
        self.assertEqual(
            self.session.query(SourceRefresh).filter_by(
                restaurant_id=self.restaurant.id
            ).count(),
            0,
        )

    def test_report_queues_missing_sources_once_and_returns_database_report(self):
        first_background = BackgroundTasks()
        first = get_restaurant_report(
            self.restaurant.id,
            first_background,
            self.session,
        )
        second_background = BackgroundTasks()
        second = get_restaurant_report(
            self.restaurant.id,
            second_background,
            self.session,
        )

        self.assertEqual(
            set(first["refresh_queued"]),
            {"official", "news", "public_report", "business_response"},
        )
        self.assertEqual(len(first_background.tasks), 1)
        self.assertEqual(second["refresh_queued"], [])
        self.assertEqual(len(second_background.tasks), 0)
        self.assertEqual(first["evidence"], [])
        self.assertEqual(first["risk_summary"]["score"], None)
        RestaurantReportResponse.model_validate(first)

    def test_fresh_report_is_served_without_queuing_sources(self):
        now = datetime.now(timezone.utc).replace(tzinfo=None)
        self.session.add_all(
            [
                SourceRefresh(
                    restaurant_id=self.restaurant.id,
                    source_type=source_type,
                    retrieval_status="succeeded",
                    last_attempted_at=now,
                    last_succeeded_at=now - timedelta(hours=1),
                )
                for source_type in (
                    "official",
                    "news",
                    "public_report",
                    "business_response",
                )
            ]
        )
        self.session.commit()
        background = BackgroundTasks()

        report = get_restaurant_report(
            self.restaurant.id,
            background,
            self.session,
        )

        self.assertEqual(report["refresh_queued"], [])
        self.assertEqual(len(background.tasks), 0)
        self.assertEqual(
            {source["freshness_status"] for source in report["sources"]},
            {"fresh"},
        )

    def test_identity_matching_reuses_legacy_records_without_identity_keys(self):
        self.session.add(
            Restaurant(
                name=self.restaurant.name,
                branch_name=self.restaurant.branch_name,
                address=self.restaurant.address,
                city=self.restaurant.city,
                state=self.restaurant.state,
                country=self.restaurant.country,
            )
        )
        self.session.commit()
        payload = RestaurantCreate(
            name=self.restaurant.name,
            branch_name=self.restaurant.branch_name,
            address=self.restaurant.address,
            city=self.restaurant.city,
            state=self.restaurant.state,
            country=self.restaurant.country,
        )

        restaurant, created = _get_or_create_restaurant(payload, self.session)

        self.assertFalse(created)
        self.assertIsNotNone(restaurant.identity_key)
        self.assertEqual(
            self.session.query(Restaurant).filter_by(name=self.restaurant.name).count(),
            2,
        )


if __name__ == "__main__":
    unittest.main()
