"""Integration tests for the authenticated notification API."""
import os
import tempfile
import unittest

import app as mamacare_app
from notifications import notify_appointment_booked


class NotificationApiTests(unittest.TestCase):
    def setUp(self):
        self.temp_dir = tempfile.TemporaryDirectory()
        self.original_db_path = mamacare_app.DB_PATH
        mamacare_app.DB_PATH = os.path.join(self.temp_dir.name, "test.db")
        mamacare_app.app.config.update(TESTING=True, SECRET_KEY="test-secret")
        mamacare_app.init_db()
        self.client = mamacare_app.app.test_client()
        with mamacare_app.connect_db() as conn:
            appointment = conn.execute(
                "SELECT * FROM appointments WHERE contact = ?",
                ("amina@example.test",),
            ).fetchone()
            notify_appointment_booked(conn, appointment)
            conn.commit()

    def tearDown(self):
        mamacare_app.DB_PATH = self.original_db_path
        self.temp_dir.cleanup()

    def test_notification_api_requires_verified_session_contact(self):
        response = self.client.get("/api/notifications")
        self.assertEqual(response.status_code, 401)

    def test_authenticated_user_can_list_and_mark_notifications_read(self):
        with self.client.session_transaction() as session:
            session["user_contact"] = "amina@example.test"

        response = self.client.get("/api/notifications")
        self.assertEqual(response.status_code, 200)
        payload = response.get_json()
        self.assertEqual(payload["unread_count"], 1)
        notification_id = payload["notifications"][0]["id"]

        marked = self.client.post(f"/api/notifications/{notification_id}/read")
        self.assertEqual(marked.status_code, 200)
        refreshed = self.client.get("/api/notifications").get_json()
        self.assertEqual(refreshed["unread_count"], 0)
        self.assertEqual(refreshed["notifications"][0]["is_read"], 1)

    def test_authenticated_user_can_mark_all_read(self):
        with self.client.session_transaction() as session:
            session["user_contact"] = "amina@example.test"
        response = self.client.post("/api/notifications/read-all")
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.get_json()["updated_count"], 1)

    def test_user_cannot_read_another_recipient_notification(self):
        with self.client.session_transaction() as session:
            session["user_contact"] = "someone-else@example.test"
        response = self.client.get("/api/notifications")
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.get_json()["notifications"], [])
        self.assertEqual(response.get_json()["unread_count"], 0)


if __name__ == "__main__":
    unittest.main()
