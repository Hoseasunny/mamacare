"""Persistent in-app appointment notifications for MamaCare.

The in-app channel works immediately. Email, SMS and WhatsApp adapters can be
added later without changing the notification history or appointment hooks.
"""
from datetime import datetime
import sqlite3

SUPPORTED_CHANNELS = {"in_app", "email", "sms", "whatsapp"}


def init_notifications_table(conn: sqlite3.Connection) -> None:
    conn.execute("""
        CREATE TABLE IF NOT EXISTS notifications (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            appointment_id INTEGER,
            recipient_name TEXT NOT NULL,
            recipient_contact TEXT NOT NULL COLLATE NOCASE,
            event_type TEXT NOT NULL,
            title TEXT NOT NULL,
            message TEXT NOT NULL,
            channel TEXT NOT NULL DEFAULT 'in_app',
            delivery_status TEXT NOT NULL DEFAULT 'delivered',
            is_read INTEGER NOT NULL DEFAULT 0 CHECK (is_read IN (0, 1)),
            created_at TEXT NOT NULL,
            read_at TEXT,
            delivered_at TEXT,
            provider_message_id TEXT,
            FOREIGN KEY (appointment_id) REFERENCES appointments(id) ON DELETE SET NULL
        )
    """)
    conn.execute("""
        CREATE INDEX IF NOT EXISTS idx_notifications_recipient_created
        ON notifications(recipient_contact, created_at DESC, id DESC)
    """)
    conn.execute("""
        CREATE INDEX IF NOT EXISTS idx_notifications_appointment
        ON notifications(appointment_id)
    """)


def create_notification(conn, *, recipient_name, recipient_contact, event_type,
                        title, message, appointment_id=None, channel="in_app"):
    if channel not in SUPPORTED_CHANNELS:
        raise ValueError(f"Unsupported notification channel: {channel}")
    if not recipient_contact or not recipient_contact.strip():
        raise ValueError("A recipient contact is required")
    now = datetime.now().isoformat(timespec="seconds")
    delivery_status = "delivered" if channel == "in_app" else "queued"
    cursor = conn.execute("""
        INSERT INTO notifications (
            appointment_id, recipient_name, recipient_contact, event_type,
            title, message, channel, delivery_status, created_at, delivered_at
        ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
    """, (appointment_id, recipient_name.strip(), recipient_contact.strip(),
          event_type, title, message, channel, delivery_status, now,
          now if channel == "in_app" else None))
    return int(cursor.lastrowid)


def notify_appointment_booked(conn, appointment):
    return create_notification(
        conn, appointment_id=appointment["id"],
        recipient_name=appointment["patient_name"],
        recipient_contact=appointment["contact"],
        event_type="appointment_booked",
        title="Appointment request received",
        message=(f"Your {appointment['visit_type'].lower()} at "
                 f"{appointment['facility']} on {appointment['appointment_date']} "
                 "has been received and is awaiting confirmation.")
    )


def notify_appointment_status_changed(conn, appointment, old_status, new_status):
    if old_status == new_status:
        return None
    messages = {
        "Pending": "Your appointment is awaiting review.",
        "Confirmed": "Your appointment has been confirmed. Please note the scheduled date.",
        "Reschedule requested": "Your care team has requested a change to your appointment. Please contact the facility for details.",
        "Completed": "Your appointment has been marked as completed. Thank you for visiting your care team.",
        "Rejected": "Your appointment request was not approved. Please contact the facility to discuss the next steps.",
        "Cancelled": "Your appointment has been cancelled. Contact the facility if you need help booking another visit."
    }
    return create_notification(
        conn, appointment_id=appointment["id"],
        recipient_name=appointment["patient_name"],
        recipient_contact=appointment["contact"],
        event_type="appointment_status_changed",
        title=f"Appointment {new_status.lower()}",
        message=messages.get(new_status,
            f"Your appointment status changed from {old_status} to {new_status}.")
    )


def list_notifications(conn, recipient_contact, *, limit=50, unread_only=False):
    if not recipient_contact or not recipient_contact.strip():
        raise ValueError("A recipient contact is required")
    limit = max(1, min(int(limit), 100))
    sql = """
        SELECT id, appointment_id, recipient_name, recipient_contact,
               event_type, title, message, channel, delivery_status,
               is_read, created_at, read_at
        FROM notifications WHERE recipient_contact = ?
    """
    params = [recipient_contact.strip()]
    if unread_only:
        sql += " AND is_read = 0"
    sql += " ORDER BY created_at DESC, id DESC LIMIT ?"
    params.append(limit)
    return [dict(row) for row in conn.execute(sql, params).fetchall()]


def mark_notification_read(conn, notification_id, recipient_contact):
    if not recipient_contact or not recipient_contact.strip():
        return False
    cursor = conn.execute("""
        UPDATE notifications SET is_read = 1, read_at = COALESCE(read_at, ?)
        WHERE id = ? AND recipient_contact = ?
    """, (datetime.now().isoformat(timespec="seconds"),
          notification_id, recipient_contact.strip()))
    return cursor.rowcount == 1


def mark_all_notifications_read(conn, recipient_contact):
    if not recipient_contact or not recipient_contact.strip():
        return 0
    cursor = conn.execute("""
        UPDATE notifications SET is_read = 1, read_at = ?
        WHERE recipient_contact = ? AND is_read = 0
    """, (datetime.now().isoformat(timespec="seconds"), recipient_contact.strip()))
    return cursor.rowcount
