import unittest

from sqlalchemy import create_engine, inspect, text

from app.db.migrations import migrate_schema


class DatabaseMigrationTests(unittest.TestCase):
    def setUp(self):
        self.engine = create_engine("sqlite:///:memory:")
        with self.engine.begin() as connection:
            connection.execute(
                text(
                    "CREATE TABLE restaurants ("
                    "id INTEGER PRIMARY KEY, name VARCHAR NOT NULL, "
                    "address VARCHAR NOT NULL, city VARCHAR NOT NULL, "
                    "state VARCHAR NOT NULL, country VARCHAR NOT NULL, "
                    "latitude FLOAT, longitude FLOAT, cuisine VARCHAR, "
                    "created_at DATETIME)"
                )
            )
            connection.execute(
                text(
                    "CREATE TABLE risk_evidence ("
                    "id INTEGER PRIMARY KEY, restaurant_id INTEGER NOT NULL, "
                    "source_type VARCHAR NOT NULL, title VARCHAR NOT NULL, "
                    "summary TEXT NOT NULL, category VARCHAR, "
                    "source_name VARCHAR NOT NULL, source_url VARCHAR, "
                    "occurred_at DATETIME NOT NULL, verified BOOLEAN NOT NULL, "
                    "severity VARCHAR, confidence_score INTEGER, "
                    "response_status VARCHAR)"
                )
            )
            connection.execute(
                text(
                    "INSERT INTO restaurants "
                    "(id, name, address, city, state, country) "
                    "VALUES (1, 'Cafe Bahar', 'Himayatnagar', "
                    "'Hyderabad', 'Telangana', 'India')"
                )
            )
            connection.execute(
                text(
                    "INSERT INTO risk_evidence "
                    "(id, restaurant_id, source_type, title, summary, "
                    "source_name, occurred_at, verified) "
                    "VALUES (1, 1, 'official', 'Existing record', 'Saved', "
                    "'FSSAI', '2026-01-01', 0)"
                )
            )

    def tearDown(self):
        self.engine.dispose()

    def test_migration_adds_persistent_fields_idempotently(self):
        migrate_schema(self.engine)
        migrate_schema(self.engine)

        restaurant_columns = {
            column["name"]
            for column in inspect(self.engine).get_columns("restaurants")
        }
        evidence_columns = {
            column["name"]
            for column in inspect(self.engine).get_columns("risk_evidence")
        }
        with self.engine.connect() as connection:
            restaurant = connection.execute(
                text(
                    "SELECT identity_key, location_precision, aliases, "
                    "freshness_status FROM restaurants WHERE id = 1"
                )
            ).one()
            evidence_status = connection.execute(
                text("SELECT evidence_status FROM risk_evidence WHERE id = 1")
            ).scalar_one()

        self.assertIn("last_updated_at", restaurant_columns)
        self.assertIn("branch_name", restaurant_columns)
        self.assertIn("incident_at", evidence_columns)
        self.assertIn("corroborating_evidence_ids", evidence_columns)
        self.assertTrue(restaurant.identity_key)
        self.assertEqual(restaurant.location_precision, "unknown")
        self.assertEqual(restaurant.aliases, "[]")
        self.assertEqual(restaurant.freshness_status, "unavailable")
        self.assertEqual(evidence_status, "UNKNOWN")


if __name__ == "__main__":
    unittest.main()
