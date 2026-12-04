from datetime import datetime
from flask import Flask, render_template, request, redirect, url_for, flash, session
from werkzeug.security import generate_password_hash, check_password_hash
import sqlite3
from pathlib import Path
from functools import wraps

from flask import jsonify
from notifications import (
    init_notifications_table, list_notifications, mark_all_notifications_read,
    mark_notification_read, notify_appointment_booked,
    notify_appointment_status_changed,
)

app = Flask(__name__)
app.secret_key = "change-this-demo-secret-before-deployment"
DB_PATH = Path(__file__).with_name("mamacare.db")

FACILITIES = [
    {"name": "Meru Demo Maternal Clinic", "location": "Meru Town", "services": "Antenatal care, postnatal care", "phone": "0700 000 001"},
    {"name": "Green Valley Community Health Centre", "location": "Imenti", "services": "Maternal health education, clinic visits", "phone": "0700 000 002"},
    {"name": "Sunrise Family Health Centre", "location": "North Imenti", "services": "Antenatal appointments, newborn care", "phone": "0700 000 003"},
]

ARTICLES = [
    {"category": "Antenatal care", "title": "Preparing for an antenatal visit", "summary": "A practical checklist of questions and information to discuss with your healthcare professional.", "body": "Before a routine antenatal visit, consider writing down questions, noting any changes you want to discuss, and bringing the information your clinic has asked you to bring. Your healthcare professional can explain which checks are appropriate for you and when your next visit should be."},
    {"category": "Birth preparation", "title": "Planning for birth with your care team", "summary": "Topics you may wish to discuss when preparing for birth.", "body": "Ask your care team about where to go when labour begins, who to contact, transport options, what to bring, and how your support person can help. Plans can change, so follow advice from your qualified care team."},
    {"category": "Postnatal care", "title": "Keeping up with postnatal visits", "summary": "Why follow-up appointments and questions matter after birth.", "body": "Postnatal care supports the health and wellbeing of the mother and baby. Ask your healthcare professional which follow-up visits are recommended, what support is available, and who to contact if you have concerns."},
    {"category": "Newborn care", "title": "Questions to ask about newborn care", "summary": "A starter list of topics to discuss with a qualified healthcare professional.", "body": "You may wish to ask about feeding support, routine check-ups, immunization schedules, safe sleep, and where to seek help if your baby seems unwell. Use guidance from your local healthcare team."},
]

from contextlib import contextmanager


@contextmanager
def connect_db():
    """Yield a row-aware SQLite connection and always close it afterwards."""
    conn = sqlite3.connect(DB_PATH)
    conn.row_factory = sqlite3.Row
    try:
        with conn:
            yield conn
    finally:
        conn.close()

def login_required(f):
    @wraps(f)
    def decorated(*args, **kwargs):
        if "user_id" not in session:
            flash("Please log in to continue.", "error")
            return redirect(url_for("login"))
        return f(*args, **kwargs)
    return decorated

def role_required(role):
    def decorator(f):
        @wraps(f)
        def decorated(*args, **kwargs):
            if "user_id" not in session:
                flash("Please log in to continue.", "error")
                return redirect(url_for("login"))
            if session.get("role") != role:
                flash("You do not have access to that page.", "error")
                return redirect(url_for("home"))
            return f(*args, **kwargs)
        return decorated
    return decorator

def init_db():
    with connect_db() as conn:
        conn.execute("""
            CREATE TABLE IF NOT EXISTS users (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                username TEXT UNIQUE NOT NULL,
                email TEXT UNIQUE NOT NULL,
                password_hash TEXT NOT NULL,
                role TEXT NOT NULL DEFAULT 'patient',
                created_at TEXT NOT NULL
            )
        """)
        conn.execute("""
            CREATE TABLE IF NOT EXISTS user_profiles (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                user_id INTEGER UNIQUE NOT NULL,
                full_name TEXT NOT NULL,
                phone TEXT DEFAULT '',
                date_of_birth TEXT DEFAULT '',
                address TEXT DEFAULT '',
                due_date TEXT DEFAULT '',
                blood_type TEXT DEFAULT '',
                emergency_contact TEXT DEFAULT '',
                emergency_phone TEXT DEFAULT '',
                avatar_initial TEXT DEFAULT '',
                created_at TEXT NOT NULL,
                FOREIGN KEY (user_id) REFERENCES users(id)
            )
        """)
        conn.execute("""
            CREATE TABLE IF NOT EXISTS appointments (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                user_id INTEGER,
                patient_name TEXT NOT NULL,
                contact TEXT NOT NULL,
                facility TEXT NOT NULL,
                visit_type TEXT NOT NULL,
                appointment_date TEXT NOT NULL,
                notes TEXT DEFAULT '',
                status TEXT NOT NULL DEFAULT 'Pending',
                created_at TEXT NOT NULL,
                FOREIGN KEY (user_id) REFERENCES users(id)
            )
        """)
        columns = [row[1] for row in conn.execute("PRAGMA table_info(appointments)").fetchall()]
        if "user_id" not in columns:
            conn.execute("ALTER TABLE appointments ADD COLUMN user_id INTEGER")
        init_notifications_table(conn)

        count = conn.execute("SELECT COUNT(*) FROM users").fetchone()[0]
        if count == 0:
            demo_users = [
                ("demo_patient", "patient@example.test", generate_password_hash("password123"), "patient", "Amina Demo", "0700 000 001", "1992-03-14", "Meru Town, Kenya", "2026-08-15", "O+", "John Demo", "0700 000 002"),
                ("demo_provider", "provider@example.test", generate_password_hash("password123"), "provider", "Dr. Care Team Demo", "0700 000 010", "1985-06-20", "Meru Demo Maternal Clinic, Meru Town", "", "A-", "Clinic Reception", "0700 000 011"),
            ]
            for u in demo_users:
                conn.execute("INSERT INTO users (username, email, password_hash, role, created_at) VALUES (?, ?, ?, ?, ?)",
                    (u[0], u[1], u[2], u[3], datetime.now().isoformat(timespec="minutes")))
                new_user = conn.execute("SELECT id FROM users WHERE username=?", (u[0],)).fetchone()
                conn.execute("""INSERT INTO user_profiles
                    (user_id, full_name, phone, date_of_birth, address, due_date, blood_type, emergency_contact, emergency_phone, avatar_initial, created_at)
                    VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)""",
                    (new_user[0], u[4], u[5], u[6], u[7], u[8], u[9], u[10], u[11], u[4][0].upper(), datetime.now().isoformat(timespec="minutes")))
        demo_patient = conn.execute("SELECT id FROM users WHERE role='patient' ORDER BY id LIMIT 1").fetchone()
        if demo_patient:
            conn.execute("UPDATE appointments SET user_id=? WHERE user_id IS NULL", (demo_patient[0],))

        # Backfill profiles for users created before this migration
        demo_profile_names = {
            "demo_patient": "Amina Demo",
            "demo_provider": "Dr. Care Team Demo",
        }
        users_without_profile = conn.execute("""
            SELECT u.id, u.username FROM users u
            LEFT JOIN user_profiles p ON p.user_id = u.id
            WHERE p.id IS NULL
        """).fetchall()
        for row in users_without_profile:
            full = demo_profile_names.get(row["username"], row["username"])
            conn.execute("""INSERT INTO user_profiles
                (user_id, full_name, phone, date_of_birth, address, due_date, blood_type, emergency_contact, emergency_phone, avatar_initial, created_at)
                VALUES (?, ?, '', '', '', '', '', '', '', ?, ?)""",
                (row["id"], full, full[0].upper(), datetime.now().isoformat(timespec="minutes")))

        count = conn.execute("SELECT COUNT(*) FROM appointments").fetchone()[0]
        if count == 0:
            patient_row = conn.execute("SELECT id FROM users WHERE role='patient' LIMIT 1").fetchone()
            patient_id = patient_row[0] if patient_row else None
            demo = [
                (patient_id, "Amina Demo", "amina@example.test", FACILITIES[0]["name"], "Antenatal visit", "2026-12-08", "Routine appointment request", "Pending"),
                (patient_id, "Grace Sample", "grace@example.test", FACILITIES[1]["name"], "Postnatal visit", "2026-12-10", "Follow-up discussion", "Confirmed"),
                (patient_id, "Lydia Example", "lydia@example.test", FACILITIES[2]["name"], "Antenatal visit", "2026-12-12", "First visit", "Pending"),
            ]
            for row in demo:
                conn.execute("""INSERT INTO appointments
                    (user_id, patient_name, contact, facility, visit_type, appointment_date, notes, status, created_at)
                    VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)""",
                    (*row, datetime.now().isoformat(timespec="minutes")))
        conn.commit()



def authenticated_notification_contact():
    """Return the contact bound to the authenticated account session."""
    contact = session.get("user_contact")
    return str(contact).strip() if contact else None


@app.route("/api/notifications", methods=["GET"])
def api_notifications():
    contact = authenticated_notification_contact()
    if not contact:
        return jsonify({"error": "Authentication is required to view notifications."}), 401
    try:
        limit = int(request.args.get("limit", 50))
    except ValueError:
        return jsonify({"error": "limit must be an integer."}), 400
    unread_only = request.args.get("unread_only", "false").lower() in ("1", "true", "yes")
    with connect_db() as conn:
        items = list_notifications(conn, contact, limit=limit, unread_only=unread_only)
        unread_count = conn.execute(
            "SELECT COUNT(*) FROM notifications WHERE recipient_contact = ? AND is_read = 0",
            (contact,),
        ).fetchone()[0]
    return jsonify({"notifications": items, "unread_count": unread_count})


@app.route("/api/notifications/<int:notification_id>/read", methods=["POST"])
def api_mark_notification_read(notification_id):
    contact = authenticated_notification_contact()
    if not contact:
        return jsonify({"error": "Authentication is required to update notifications."}), 401
    with connect_db() as conn:
        marked = mark_notification_read(conn, notification_id, contact)
        conn.commit()
    if not marked:
        return jsonify({"error": "Notification not found for this user."}), 404
    return jsonify({"success": True, "notification_id": notification_id, "is_read": True})


@app.route("/api/notifications/read-all", methods=["POST"])
def api_mark_all_notifications_read():
    contact = authenticated_notification_contact()
    if not contact:
        return jsonify({"error": "Authentication is required to update notifications."}), 401
    with connect_db() as conn:
        updated_count = mark_all_notifications_read(conn, contact)
        conn.commit()
    return jsonify({"success": True, "updated_count": updated_count})


def notification_recipient_appointment(conn, appointment):
    """Use the authenticated account email rather than a form-supplied contact."""
    record = dict(appointment)
    user_id = record.get("user_id")
    if user_id:
        user = conn.execute("SELECT email FROM users WHERE id = ?", (user_id,)).fetchone()
        if user:
            record["contact"] = user["email"]
    return record

@app.context_processor
def inject_globals():
    profile = None
    if "user_id" in session:
        with connect_db() as conn:
            profile = conn.execute("SELECT * FROM user_profiles WHERE user_id=?", (session["user_id"],)).fetchone()
    return {"current_role": session.get("role", "patient"), "current_user": session.get("username"), "current_profile": profile}

@app.route("/")
def home():
    return render_template("index.html", facilities=FACILITIES)

@app.route("/register", methods=["GET", "POST"])
def register():
    if request.method == "POST":
        username = request.form.get("username", "").strip()
        email = request.form.get("email", "").strip()
        password = request.form.get("password", "").strip()
        role = request.form.get("role", "patient")
        if role not in ("patient", "provider"):
            role = "patient"
        if not all([username, email, password]):
            flash("All fields are required.", "error")
            return redirect(url_for("register"))
        full_name = request.form.get("full_name", "").strip() or username
        phone = request.form.get("phone", "").strip()
        try:
            with connect_db() as conn:
                conn.execute("INSERT INTO users (username, email, password_hash, role, created_at) VALUES (?, ?, ?, ?, ?)",
                    (username, email, generate_password_hash(password), role, datetime.now().isoformat(timespec="minutes")))
                new_user = conn.execute("SELECT id FROM users WHERE username=?", (username,)).fetchone()
                conn.execute("""INSERT INTO user_profiles
                    (user_id, full_name, phone, date_of_birth, address, due_date, blood_type, emergency_contact, emergency_phone, avatar_initial, created_at)
                    VALUES (?, ?, ?, '', '', '', '', '', '', ?, ?)""",
                    (new_user[0], full_name, phone, full_name[0].upper() if full_name else username[0].upper(), datetime.now().isoformat(timespec="minutes")))
                conn.commit()
            flash("Account created successfully. Please log in.", "success")
            return redirect(url_for("login"))
        except sqlite3.IntegrityError:
            flash("Username or email already exists.", "error")
            return redirect(url_for("register"))
    return render_template("register.html")

@app.route("/login", methods=["GET", "POST"])
def login():
    if request.method == "POST":
        username = request.form.get("username", "").strip()
        password = request.form.get("password", "").strip()
        with connect_db() as conn:
            user = conn.execute("SELECT * FROM users WHERE username=?", (username,)).fetchone()
        if user and check_password_hash(user["password_hash"], password):
            session.clear()
            session["user_id"] = user["id"]
            session["username"] = user["username"]
            session["role"] = user["role"]
            session["user_contact"] = user["email"]
            flash(f"Welcome back, {user['username']}!", "success")
            return redirect(url_for("patient_dashboard" if user["role"] == "patient" else "provider_dashboard"))
        flash("Invalid username or password.", "error")
        return redirect(url_for("login"))
    return render_template("login.html")

@app.route("/logout")
def logout():
    session.clear()
    flash("You have been logged out.", "info")
    return redirect(url_for("home"))

@app.route("/choose-role/<role>")
def choose_role(role):
    if "user_id" not in session:
        return redirect(url_for("login"))
    return redirect(url_for("patient_dashboard" if session.get("role") == "patient" else "provider_dashboard"))

@app.route("/patient")
@login_required
def patient_dashboard():
    if session.get("role") != "patient":
        flash("Patient access only.", "error")
        return redirect(url_for("provider_dashboard"))
    with connect_db() as conn:
        profile = conn.execute("SELECT * FROM user_profiles WHERE user_id=?", (session["user_id"],)).fetchone()
        appointments = conn.execute(
            "SELECT * FROM appointments WHERE user_id=? ORDER BY appointment_date ASC, id DESC",
            (session["user_id"],)
        ).fetchall()
    return render_template("patient_dashboard.html", appointments=appointments[:5], profile=profile)

@app.route("/provider")
@login_required
def provider_dashboard():
    if session.get("role") != "provider":
        flash("Provider access only.", "error")
        return redirect(url_for("patient_dashboard"))
    with connect_db() as conn:
        profile = conn.execute("SELECT * FROM user_profiles WHERE user_id=?", (session["user_id"],)).fetchone()
        appointments = conn.execute(
            "SELECT * FROM appointments ORDER BY appointment_date ASC, id DESC"
        ).fetchall()
        total = conn.execute("SELECT COUNT(*) FROM appointments").fetchone()[0]
        pending = conn.execute("SELECT COUNT(*) FROM appointments WHERE status='Pending'").fetchone()[0]
        confirmed = conn.execute("SELECT COUNT(*) FROM appointments WHERE status='Confirmed'").fetchone()[0]
    return render_template("provider_dashboard.html", appointments=appointments, total=total, pending=pending, confirmed=confirmed, profile=profile)

@app.route("/appointments", methods=["GET", "POST"])
@login_required
def appointments():
    if request.method == "POST":
        patient_name = request.form.get("patient_name", "").strip()
        contact = request.form.get("contact", "").strip()
        facility = request.form.get("facility", "").strip()
        visit_type = request.form.get("visit_type", "").strip()
        appointment_date = request.form.get("appointment_date", "").strip()
        notes = request.form.get("notes", "").strip()

        if not all([patient_name, contact, facility, visit_type, appointment_date]):
            flash("Please complete all required fields.", "error")
            return redirect(url_for("appointments"))

        try:
            chosen_date = datetime.strptime(appointment_date, "%Y-%m-%d").date()
            if chosen_date < datetime.now().date():
                flash("Please choose today or a future date.", "error")
                return redirect(url_for("appointments"))
        except ValueError:
            flash("Please enter a valid appointment date.", "error")
            return redirect(url_for("appointments"))

        allowed_facilities = {f["name"] for f in FACILITIES}
        if facility not in allowed_facilities:
            flash("Please select a facility from the list.", "error")
            return redirect(url_for("appointments"))

        with connect_db() as conn:
            cursor = conn.execute("""INSERT INTO appointments
                (user_id, patient_name, contact, facility, visit_type, appointment_date, notes, status, created_at)
                VALUES (?, ?, ?, ?, ?, ?, ?, 'Pending', ?)""",
                (session["user_id"], patient_name, contact, facility, visit_type, appointment_date, notes, datetime.now().isoformat(timespec="minutes")))
            appointment = conn.execute("SELECT * FROM appointments WHERE id = ?", (cursor.lastrowid,)).fetchone()
            notify_appointment_booked(conn, notification_recipient_appointment(conn, appointment))
            conn.commit()
        flash("Your demo appointment request has been submitted.", "success")
        return redirect(url_for("patient_dashboard"))

    return render_template("appointments.html", facilities=FACILITIES)

@app.route("/provider/appointment/<int:appointment_id>/status", methods=["POST"])
@login_required
def update_status(appointment_id):
    if session.get("role") != "provider":
        flash("Provider access only.", "error")
        return redirect(url_for("home"))
    status = request.form.get("status")
    if status not in ("Pending", "Confirmed", "Reschedule requested", "Completed"):
        flash("That status is not valid.", "error")
    else:
        with connect_db() as conn:
            appointment = conn.execute("SELECT * FROM appointments WHERE id = ?", (appointment_id,)).fetchone()
            if appointment is None:
                flash("Appointment not found.", "error")
                return redirect(url_for("provider_dashboard"))
            old_status = appointment["status"]
            if old_status != status:
                conn.execute("UPDATE appointments SET status=? WHERE id=?", (status, appointment_id))
                updated = conn.execute("SELECT * FROM appointments WHERE id = ?", (appointment_id,)).fetchone()
                notify_appointment_status_changed(
                    conn, notification_recipient_appointment(conn, updated), old_status, status
                )
                conn.commit()
        flash("Appointment status updated.", "success")
    return redirect(url_for("provider_dashboard"))

@app.route("/facilities")
def facilities():
    return render_template("facilities.html", facilities=FACILITIES)

@app.route("/library")
def library():
    return render_template("library.html", articles=ARTICLES)

@app.route("/library/<int:article_id>")
def article(article_id):
    if article_id < 1 or article_id > len(ARTICLES):
        return redirect(url_for("library"))
    return render_template("article.html", article=ARTICLES[article_id - 1])

@app.route("/about")
def about():
    return render_template("about.html")

if __name__ == "__main__":
    init_db()
    app.run(debug=True)
