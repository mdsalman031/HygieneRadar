import unittest
from unittest.mock import patch

from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

from app.api.v1.maps import search_restaurants
from app.db.models import Base, Restaurant, Review, RiskEvidence
from app.seed_sample import seed_sample_data


class RestaurantSeedTests(unittest.TestCase):
    def setUp(self):
        self.engine = create_engine("sqlite:///:memory:")
        Base.metadata.create_all(bind=self.engine)
        self.session_factory = sessionmaker(bind=self.engine)

    def tearDown(self):
        self.engine.dispose()

    def test_seed_replaces_previous_sample_directory_with_supplied_dataset(self):
        with self.session_factory() as session:
            previous_sample = Restaurant(
                name="Jewel of Nizam - The Minar",
                address="Gandipet",
                city="Hyderabad",
                state="Telangana",
                country="India",
            )
            previous_madhapur = Restaurant(
                name="Madhapur Bawarchi",
                address="Ayyappa Society, Madhapur",
                city="Hyderabad",
                state="Telangana",
                country="India",
                latitude=17.4484,
                longitude=78.3915,
                location_precision="approximate",
            )
            session.add_all([previous_sample, previous_madhapur])
            session.commit()

        with patch("app.seed_sample.engine", self.engine), patch(
            "app.seed_sample.SessionLocal", self.session_factory
        ):
            first_result = seed_sample_data()
            second_result = seed_sample_data()

        with self.session_factory() as session:
            restaurants = session.query(Restaurant).all()
            names = {restaurant.name for restaurant in restaurants}
            madhapur = session.query(Restaurant).filter_by(
                name="Madhapur Bawarchi"
            ).one()
            mehfil = session.query(Restaurant).filter_by(
                name="Mehfil Restaurant"
            ).one()
            search_results = search_restaurants(
                q="Madhapur Bawarchi",
                limit=6,
                db=session,
            )
            shah_results = search_restaurants(
                q="Shah Ghouse Shalibanda",
                limit=6,
                db=session,
            )
            mukkaram_results = search_restaurants(
                q="Mukkaram",
                limit=6,
                db=session,
            )
            evidence_count = session.query(RiskEvidence).count()
            evidence = (
                session.query(RiskEvidence)
                .filter(RiskEvidence.restaurant_id == mehfil.id)
                .all()
            )
            madhapur_evidence = (
                session.query(RiskEvidence)
                .filter(RiskEvidence.restaurant_id == madhapur.id)
                .all()
            )
            mukkaram = session.query(Restaurant).filter_by(
                name="Mukkaram / Mukarram"
            ).one()

        self.assertEqual(len(restaurants), 14)
        self.assertNotIn("Jewel of Nizam - The Minar", names)
        self.assertIn("Madhapur Bawarchi", names)
        self.assertIn("Lucky Restaurant", names)
        self.assertEqual(first_result["restaurants_total"], 14)
        self.assertTrue(
            all(
                restaurant.has_valid_coordinates
                for restaurant in restaurants
                if restaurant.name != "Mukkaram / Mukarram"
            )
        )
        self.assertEqual(
            {restaurant.location_precision for restaurant in restaurants},
            {"exact", "approximate", "unknown"},
        )
        self.assertEqual(madhapur.address, "Ayyappa Society, Madhapur")
        self.assertEqual(madhapur.latitude, 17.450549)
        self.assertEqual(madhapur.longitude, 78.392724)
        self.assertEqual(madhapur.location_precision, "exact")
        self.assertEqual(mukkaram.latitude, None)
        self.assertEqual(mukkaram.location_precision, "unknown")
        self.assertEqual([item["name"] for item in mukkaram_results], ["Mukkaram / Mukarram"])
        self.assertIsNone(mukkaram_results[0]["risk_score"])
        self.assertEqual(mukkaram_results[0]["risk_score_basis"], "unavailable")
        self.assertEqual([item["name"] for item in search_results], ["Madhapur Bawarchi"])
        self.assertEqual(search_results[0]["risk_score_basis"], "provisional")
        self.assertGreater(search_results[0]["risk_score"], 0)
        self.assertEqual(
            [item["name"] for item in shah_results],
            ["Shah Ghouse Cafe"],
        )
        self.assertEqual(shah_results[0]["risk_score_basis"], "provisional")
        self.assertEqual(evidence_count, 28)
        self.assertEqual({item.source_type for item in evidence}, {"news", "public_report"})
        self.assertTrue(all(not item.verified for item in evidence))
        self.assertTrue(
            any("improvement notice" in item.summary for item in evidence)
        )
        madhapur_report = next(
            item for item in madhapur_evidence if item.source_type == "news"
        )
        self.assertEqual(
            madhapur_report.source_url,
            "https://www.siasat.com/licences-of-matam-al-yamani-madhapur-bawarchi-halted-over-food-hygiene-3582899/",
        )
        self.assertIn("thenewsminute.com", madhapur_report.corroborating_urls)
        self.assertEqual(first_result["restaurants_added"], 13)
        self.assertEqual(first_result["evidence_records_added"], 28)
        self.assertEqual(second_result["restaurants_added"], 0)
        self.assertEqual(second_result["evidence_records_added"], 0)

    def test_seed_preserves_verified_coordinates_on_existing_restaurants(self):
        with self.session_factory() as session:
            restaurant = Restaurant(
                name="Madhapur Bawarchi",
                address="Ayyappa Society, Madhapur",
                city="Hyderabad",
                state="Telangana",
                country="India",
                latitude=17.4486,
                longitude=78.3920,
                location_precision="exact",
            )
            session.add(restaurant)
            session.commit()

        with patch("app.seed_sample.engine", self.engine), patch(
            "app.seed_sample.SessionLocal", self.session_factory
        ):
            seed_sample_data()

        with self.session_factory() as session:
            restaurant = session.query(Restaurant).filter_by(
                name="Madhapur Bawarchi"
            ).one()

        self.assertEqual(restaurant.latitude, 17.4486)
        self.assertEqual(restaurant.longitude, 78.3920)
        self.assertEqual(restaurant.location_precision, "exact")

    def test_seed_preserves_user_reviews_on_previous_directory_rows(self):
        with self.session_factory() as session:
            previous = Restaurant(
                name="Cafe Bahar",
                address="Himayatnagar",
                city="Hyderabad",
                state="Telangana",
                country="India",
            )
            session.add(previous)
            session.flush()
            session.add(
                Review(
                    restaurant_id=previous.id,
                    user_name="Customer",
                    rating=4,
                    review_text="Existing user contribution.",
                )
            )
            session.commit()

        with patch("app.seed_sample.engine", self.engine), patch(
            "app.seed_sample.SessionLocal", self.session_factory
        ):
            seed_sample_data()

        with self.session_factory() as session:
            previous = session.query(Restaurant).filter_by(name="Cafe Bahar").one()
            review = session.query(Review).filter_by(restaurant_id=previous.id).one()

        self.assertEqual(review.review_text, "Existing user contribution.")


if __name__ == "__main__":
    unittest.main()
