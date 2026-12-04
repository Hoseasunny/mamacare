import tempfile
import unittest
from pathlib import Path

import app as mama_app
import drug_access


class ProviderMedicinePickerTests(unittest.TestCase):
    def setUp(self):
        self.temp_dir = tempfile.TemporaryDirectory()
        self.original_db_path = mama_app.DB_PATH
        mama_app.DB_PATH = Path(self.temp_dir.name) / "mamacare-test.db"
        mama_app.init_db()
        with mama_app.connect_db() as conn:
            provider = conn.execute(
                "SELECT id FROM users WHERE username='demo_provider'"
            ).fetchone()
            self.provider_id = provider["id"]
            self.facility_id = conn.execute(
                "SELECT id FROM facilities WHERE is_active=1 ORDER BY id LIMIT 1"
            ).fetchone()["id"]
            self.medicines = drug_access.list_medicines(conn)
        self.client = mama_app.app.test_client()
        with self.client.session_transaction() as session:
            session["user_id"] = self.provider_id
            session["username"] = "demo_provider"
            session["role"] = "provider"
            session["user_contact"] = "provider@example.test"

    def tearDown(self):
        mama_app.DB_PATH = self.original_db_path
        self.temp_dir.cleanup()

    def test_catalogue_is_seeded_with_a_broad_generic_list(self):
        names = {item["name"] for item in self.medicines}
        self.assertGreaterEqual(len(names), 100)
        self.assertIn("Folic acid", names)
        self.assertIn("Iron + Folic acid", names)
        self.assertIn("Oxytocin", names)
        self.assertIn("Paracetamol", names)

    def test_provider_can_search_catalogue_and_submit_custom_medicine(self):
        response = self.client.get("/provider/medicine-access")
        self.assertEqual(response.status_code, 200)
        self.assertIn(b"provider-medicine-options", response.data)
        self.assertIn(b"Folic acid", response.data)

        response = self.client.post("/provider/medicine-access", data={
            "medicine_name": "My locally listed medicine",
            "facility_id": str(self.facility_id),
            "availability": "reported_available",
            "quantity_note": "Demo report",
        })
        self.assertEqual(response.status_code, 200)
        with mama_app.connect_db() as conn:
            medicine = conn.execute(
                "SELECT id FROM medicines WHERE name=?",
                ("My locally listed medicine",),
            ).fetchone()
            report = conn.execute(
                "SELECT medicine_id, facility_id, availability FROM medicine_stock_reports"
            ).fetchone()
        self.assertIsNotNone(medicine)
        self.assertEqual(report["medicine_id"], medicine["id"])
        self.assertEqual(report["facility_id"], self.facility_id)
        self.assertEqual(report["availability"], "reported_available")

    def test_existing_medicine_lookup_is_case_insensitive_and_does_not_duplicate(self):
        with mama_app.connect_db() as conn:
            original_id = drug_access.get_or_create_medicine(conn, "Folic acid")
            resolved_id = drug_access.get_or_create_medicine(conn, "  FOLIC ACID  ")
            count = conn.execute(
                "SELECT COUNT(*) FROM medicines WHERE lower(name)=lower('Folic acid')"
            ).fetchone()[0]
        self.assertEqual(original_id, resolved_id)
        self.assertEqual(count, 1)


if __name__ == "__main__":
    unittest.main()
