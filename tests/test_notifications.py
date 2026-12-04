"""Unit tests for MamaCare's persistent notification service."""
import sqlite3
import unittest

from notifications import (
    init_notifications_table,
    list_notifications,
    mark_all_notifications_read,
    mark_notification_read,
    notify_appointment_booked,
    notify_appointment_status_changed,
)


class NotificationServiceTests(unittest.TestCase):
    def setUp(self):
        self.conn = sqlite3.connect(":memory:")
        self.conn.row_factory = sqlite3.Row
        self.conn.execute("""
            CREATE TABLE appointments (
                id INTEGER PRIMARY KEY, patient_name TEXT, contact TEXT,
                facility TEXT, visit_type TEXT, appointment_date TEXT
            )
        """)
        init_notifications_table(self.conn)
        self.appointment = {
            "id": 12,
            "patient_name": "Amina Demo",
            "contact": "amina@example.test",
            "facility": "Meru Demo Maternal Clinic",
            "visit_type": "Antenatal visit",
            "appointment_date": "2026-12-08",
        }

    def tearDown(self):
        self.conn.close()

    def test_booking_creates_persistent_unread_notification(self):
        notification_id = notify_appointment_booked(self.conn, self.appointment)
        rows = list_notifications(self.conn, "AMINA@example.test")
        self.assertEqual(rows[0]["id"], notification_id)
        self.assertEqual(rows[0]["event_type"], "appointment_booked")
        self.assertEqual(rows[0]["is_read"], 0)
        self.assertIn("awaiting confirmation", rows[0]["message"])

    def test_status_change_creates_notification(self):
        notification_id = notify_appointment_status_changed(
            self.conn, self.appointment, "Pending", "Confirmed"
        )
        rows = list_notifications(self.conn, "amina@example.test")
        self.assertEqual(rows[0]["id"], notification_id)
        self.assertEqual(rows[0]["title"], "Appointment confirmed")
        self.assertIn("confirmed", rows[0]["message"])

    def test_unchanged_status_does_not_create_duplicate(self):
        result = notify_appointment_status_changed(
            self.conn, self.appointment, "Pending", "Pending"
        )
        self.assertIsNone(result)
        self.assertEqual(list_notifications(self.conn, "amina@example.test"), [])

    def test_read_state_is_scoped_to_recipient(self):
        notification_id = notify_appointment_booked(self.conn, self.appointment)
        self.assertFalse(mark_notification_read(self.conn, notification_id, "other@example.test"))
        self.assertTrue(mark_notification_read(self.conn, notification_id, "amina@example.test"))
        self.assertEqual(list_notifications(self.conn, "amina@example.test")[0]["is_read"], 1)
        self.assertEqual(list_notifications(self.conn, "amina@example.test", unread_only=True), [])

    def test_mark_all_read_and_limit_are_supported(self):
        notify_appointment_booked(self.conn, self.appointment)
        notify_appointment_status_changed(self.conn, self.appointment, "Pending", "Confirmed")
        self.assertEqual(len(list_notifications(self.conn, "amina@example.test", limit=1)), 1)
        self.assertEqual(mark_all_notifications_read(self.conn, "amina@example.test"), 2)
        self.assertEqual(list_notifications(self.conn, "amina@example.test", unread_only=True), [])


if __name__ == "__main__":
    unittest.main()
