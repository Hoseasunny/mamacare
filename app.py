from datetime import datetime
from flask import Flask, render_template, request, redirect, url_for, flash, session
from werkzeug.security import generate_password_hash, check_password_hash
import sqlite3
import appointments as appts
import facilities as facility_data
import analytics as analytics_data
import drug_access as drug_data
import maternal_care
from pathlib import Path
from functools import wraps

from flask import jsonify, send_from_directory
from notifications import (
    init_notifications_table, list_notifications, mark_all_notifications_read,
    mark_notification_read, notify_appointment_booked,
    notify_appointment_status_changed,
)

app = Flask(__name__)
app.secret_key = "change-this-demo-secret-before-deployment"
DB_PATH = Path(__file__).with_name("mamacare.db")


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
        appts.ensure_schema(conn)

        columns = [row[1] for row in conn.execute("PRAGMA table_info(appointments)").fetchall()]
        if "user_id" not in columns:
            conn.execute("ALTER TABLE appointments ADD COLUMN user_id INTEGER")
        init_notifications_table(conn)
        facility_data.init_db(conn)
        drug_data.init_schema(conn)
        maternal_care.init_schema(conn)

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
                (patient_id, "Amina Demo", "amina@example.test", facility_data.list_facilities(conn)[0]["name"], "Antenatal visit", "2026-12-08", "Routine appointment request", "Pending"),
                (patient_id, "Grace Sample", "grace@example.test", facility_data.list_facilities(conn)[1]["name"], "Postnatal visit", "2026-12-10", "Follow-up discussion", "Confirmed"),
                (patient_id, "Lydia Example", "lydia@example.test", facility_data.list_facilities(conn)[2]["name"], "Antenatal visit", "2026-12-12", "First visit", "Pending"),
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
    with connect_db() as conn:
        facilities = facility_data.list_facilities(conn)
    return render_template("index.html", facilities=facilities)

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
            return redirect(url_for({"patient": "patient_dashboard", "provider": "provider_dashboard", "admin": "admin_dashboard"}.get(user["role"], "home")))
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
    return redirect(url_for({"patient": "patient_dashboard", "provider": "provider_dashboard", "admin": "admin_dashboard"}.get(session.get("role"), "home")))


@app.route("/patient")
@login_required
def patient_dashboard():
    if session.get("role") != "patient":
        flash("Patient access only.", "error")
        return redirect(url_for("provider_dashboard"))
    show_all = request.args.get("all") == "1"
    with connect_db() as conn:
        profile = conn.execute("SELECT * FROM user_profiles WHERE user_id=?", (session["user_id"],)).fetchone()
        appointments, _ = appts.search(conn, user_id=session["user_id"],
                                       limit=500 if show_all else 5)
    return render_template("patient_dashboard.html", appointments=appointments, profile=profile,
                           show_all=show_all, today=datetime.now().date().isoformat())

@app.route("/provider")
@login_required
def provider_dashboard():
    if session.get("role") != "provider":
        flash("Provider access only.", "error")
        return redirect(url_for("patient_dashboard"))
    # filters via query string: /provider?status=Pending&facility=...&date_from=2026-12-01&q=amina
    with connect_db() as conn:
        profile = conn.execute("SELECT * FROM user_profiles WHERE user_id=?", (session["user_id"],)).fetchone()
        appointments, _ = appts.search(conn, **appts.filters_from_request(request.args))
        counts = appts.status_counts(conn)
        facilities = facility_data.list_facilities(conn)
    return render_template("provider_dashboard.html", appointments=appointments, profile=profile,
                           total=counts["total"], pending=counts["Pending"], confirmed=counts["Confirmed"],
                           filters=appts.filters_from_request(request.args), facilities=facilities,
                           statuses=appts.ALL_STATUSES, transitions=appts.TRANSITIONS)

@app.route("/facilities")
def facilities():
    with connect_db() as conn:
        facilities = facility_data.list_facilities(conn)
    return render_template("facilities.html", facilities=facilities)

@app.route("/library")
def library():
    with connect_db() as conn:
        articles = facility_data.list_articles(conn)
    return render_template("library.html", articles=articles)

@app.route("/library/<int:article_id>")
def article(article_id):
    with connect_db() as conn:
        selected = facility_data.get_article(conn, article_id)
    if not selected:
        return redirect(url_for("library"))
    return render_template("article.html", article=selected)

@app.route("/about")
def about():
    return render_template("about.html")

# Role D: database-backed facility and health-content administration.
# Admin accounts must be provisioned by a trusted operator; public signup cannot create admins.
@app.route("/admin")
@login_required
@role_required("admin")
def admin_dashboard():
    with connect_db() as conn:
        return render_template("admin_dashboard.html",
            facilities=facility_data.list_facilities(conn, active_only=False),
            articles=facility_data.list_articles(conn, published_only=False),
            medicines=drug_data.list_medicines(conn, active_only=False),
            requests=drug_data.list_access_requests(conn))

@app.route("/api/admin/facilities", methods=["GET", "POST"])
@login_required
@role_required("admin")
def admin_facilities_api():
    with connect_db() as conn:
        if request.method == "GET":
            return jsonify({"items": facility_data.list_facilities(conn, active_only=False)})
        try:
            ident = facility_data.create_facility(conn, request.get_json(silent=True) or request.form)
            conn.commit()
            return jsonify({"id": ident}), 201
        except (ValueError, sqlite3.IntegrityError) as exc:
            return jsonify({"error": str(exc)}), 400

@app.route("/api/admin/facilities/<int:facility_id>", methods=["PUT", "PATCH", "DELETE"])
@login_required
@role_required("admin")
def admin_facility_detail(facility_id):
    with connect_db() as conn:
        if request.method == "DELETE":
            ok = facility_data.delete_facility(conn, facility_id)
        else:
            try:
                ok = facility_data.update_facility(conn, facility_id, request.get_json(silent=True) or request.form)
            except ValueError as exc:
                return jsonify({"error": str(exc)}), 400
        conn.commit()
    return jsonify({"success": True}) if ok else (jsonify({"error": "Facility not found."}), 404)

@app.route("/api/admin/articles", methods=["GET", "POST"])
@login_required
@role_required("admin")
def admin_articles_api():
    with connect_db() as conn:
        if request.method == "GET":
            return jsonify({"items": facility_data.list_articles(conn, published_only=False)})
        try:
            ident = facility_data.create_article(conn, request.get_json(silent=True) or request.form)
            conn.commit()
            return jsonify({"id": ident}), 201
        except (ValueError, sqlite3.IntegrityError) as exc:
            return jsonify({"error": str(exc)}), 400

@app.route("/api/admin/articles/<int:article_id>", methods=["PUT", "PATCH", "DELETE"])
@login_required
@role_required("admin")
def admin_article_detail(article_id):
    with connect_db() as conn:
        if request.method == "DELETE":
            ok = facility_data.delete_article(conn, article_id)
        else:
            try:
                ok = facility_data.update_article(conn, article_id, request.get_json(silent=True) or request.form)
            except ValueError as exc:
                return jsonify({"error": str(exc)}), 400
        conn.commit()
    return jsonify({"success": True}) if ok else (jsonify({"error": "Article not found."}), 404)

# Role E: provider analytics, calculated with aggregate SQL.
@app.route("/provider/analytics")
@login_required
@role_required("provider")
def provider_analytics():
    with connect_db() as conn:
        metrics = analytics_data.provider_analytics(conn, session["user_id"],
            days=request.args.get("days", 30, type=int))
    return render_template("provider_analytics.html", metrics=metrics)

# Role F / Track 4: medicine access coordination, not prescribing or dispensing.
@app.route("/medicine-access")
def medicine_access_catalogue():
    with connect_db() as conn:
        catalogue = drug_data.catalogue(conn)
        medicines = drug_data.list_medicines(conn)
        facilities = facility_data.list_facilities(conn)
    return render_template("medicine_access.html", catalogue=catalogue,
                           medicines=medicines, facilities=facilities)

@app.route("/medicine-access/request", methods=["POST"])
@login_required
@role_required("patient")
def medicine_access_request():
    data = request.form
    try:
        with connect_db() as conn:
            drug_data.create_access_request(conn, int(data.get("medicine_id", "")),
                int(data.get("facility_id", "")), session["user_id"], data.get("note", ""))
            conn.commit()
        flash("Your medicine-access enquiry has been sent to the facility team.", "success")
    except (ValueError, TypeError) as exc:
        flash(str(exc) or "Please select a valid medicine and facility.", "error")
    return redirect(url_for("medicine_access_catalogue"))

@app.route("/provider/medicine-access", methods=["GET", "POST"])
@login_required
@role_required("provider")
def provider_medicine_access():
    with connect_db() as conn:
        if request.method == "POST":
            data = request.form
            try:
                medicine_id = drug_data.get_or_create_medicine(conn, data.get("medicine_name", ""))
                drug_data.report_availability(conn, medicine_id,
                    int(data.get("facility_id", "")), data.get("availability", "unknown"),
                    data.get("quantity_note", ""), session["user_id"])
                conn.commit()
                flash("Facility-reported availability saved.", "success")
            except (ValueError, TypeError) as exc:
                flash(str(exc) or "Could not save the availability report.", "error")
        return render_template("provider_medicine_access.html",
            medicines=drug_data.list_medicines(conn),
            facilities=facility_data.list_facilities(conn),
            requests=drug_data.list_access_requests(conn))

@app.route("/api/admin/medicines", methods=["GET", "POST"])
@login_required
@role_required("admin")
def admin_medicines_api():
    with connect_db() as conn:
        if request.method == "GET":
            return jsonify({"items": drug_data.list_medicines(conn, active_only=False)})
        try:
            ident = drug_data.create_medicine(conn, request.get_json(silent=True) or request.form)
            conn.commit()
            return jsonify({"id": ident}), 201
        except (ValueError, sqlite3.IntegrityError) as exc:
            return jsonify({"error": str(exc)}), 400

@app.route("/api/admin/medicines/<int:medicine_id>", methods=["PUT", "PATCH", "DELETE"])
@login_required
@role_required("admin")
def admin_medicine_detail(medicine_id):
    with connect_db() as conn:
        if request.method == "DELETE":
            ok = drug_data.delete_medicine(conn, medicine_id)
        else:
            try:
                ok = drug_data.update_medicine(conn, medicine_id, request.get_json(silent=True) or request.form)
            except ValueError as exc:
                return jsonify({"error": str(exc)}), 400
        conn.commit()
    return jsonify({"success": True}) if ok else (jsonify({"error": "Medicine not found."}), 404)

@app.route("/api/admin/medicine-requests/<int:request_id>", methods=["PATCH"])
@login_required
@role_required("admin")
def admin_medicine_request_status(request_id):
    data = request.get_json(silent=True) or request.form
    try:
        with connect_db() as conn:
            ok = drug_data.update_request_status(conn, request_id, data.get("status", ""))
            conn.commit()
        return jsonify({"success": True}) if ok else (jsonify({"error": "Request not found."}), 404)
    except ValueError as exc:
        return jsonify({"error": str(exc)}), 400

@app.route("/api/admin/medicine-stock", methods=["POST"])
@login_required
@role_required("admin")
def admin_medicine_stock():
    data = request.get_json(silent=True) or request.form
    try:
        with connect_db() as conn:
            ident = drug_data.report_availability(conn, int(data.get("medicine_id", "")),
                int(data.get("facility_id", "")), data.get("availability", "unknown"),
                data.get("quantity_note", ""), session["user_id"])
            conn.commit()
        return jsonify({"id": ident}), 201
    except (ValueError, TypeError) as exc:
        return jsonify({"error": str(exc)}), 400



def send_appointment_notifications(conn, payload):
    """Role C hook: turns appointment events into notifications (same transaction as the change)."""
    appointment = conn.execute("SELECT * FROM appointments WHERE id = ?", (payload["appointment_id"],)).fetchone()
    if appointment is None:
        return
    record = notification_recipient_appointment(conn, appointment)
    if payload["event"] == "created":
        notify_appointment_booked(conn, record)
    else:  # status / cancelled / rescheduled
        old, new = payload.get("old_status"), payload.get("new_status")
        if old and new and old != new:
            notify_appointment_status_changed(conn, record, old, new)

appts.on_event(send_appointment_notifications)

# Role B: appointment routes (/appointments, status, cancel, reschedule, /api/appointments)
def get_active_facilities():
    with connect_db() as conn:
        return facility_data.list_facilities(conn)

appts.register(app, connect_db, get_active_facilities, login_required=login_required)
app.register_blueprint(maternal_care.create_blueprint(connect_db))

@app.get("/sw.js")
def service_worker_file():
    response = send_from_directory(Path(__file__).with_name("static"), "sw.js",
                                   mimetype="application/javascript")
    response.headers["Service-Worker-Allowed"] = "/"
    response.headers["Cache-Control"] = "no-cache"
    return response


if __name__ == "__main__":
    init_db()
    app.run(debug=True)