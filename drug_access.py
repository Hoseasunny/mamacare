"""Role F / Track 4: medicine-access directory and request coordination.

This module records catalogue entries and facility-reported availability. It does
not prescribe, dispense, verify stock, or recommend treatment.
"""
from datetime import datetime

def init_schema(conn):
    conn.execute("""CREATE TABLE IF NOT EXISTS medicines (
        id INTEGER PRIMARY KEY AUTOINCREMENT, name TEXT NOT NULL,
        description TEXT NOT NULL DEFAULT '', access_note TEXT NOT NULL DEFAULT '',
        is_active INTEGER NOT NULL DEFAULT 1, created_at TEXT NOT NULL,
        updated_at TEXT NOT NULL, UNIQUE(name))""")
    conn.execute("""CREATE TABLE IF NOT EXISTS medicine_stock_reports (
        id INTEGER PRIMARY KEY AUTOINCREMENT, medicine_id INTEGER NOT NULL,
        facility_id INTEGER NOT NULL, availability TEXT NOT NULL
        CHECK(availability IN ('reported_available','reported_unavailable','unknown')),
        quantity_note TEXT NOT NULL DEFAULT '', reported_by INTEGER,
        reported_at TEXT NOT NULL,
        FOREIGN KEY(medicine_id) REFERENCES medicines(id),
        FOREIGN KEY(facility_id) REFERENCES facilities(id),
        FOREIGN KEY(reported_by) REFERENCES users(id))""")
    conn.execute("""CREATE TABLE IF NOT EXISTS medicine_access_requests (
        id INTEGER PRIMARY KEY AUTOINCREMENT, medicine_id INTEGER NOT NULL,
        facility_id INTEGER NOT NULL, patient_user_id INTEGER NOT NULL,
        note TEXT NOT NULL DEFAULT '', status TEXT NOT NULL DEFAULT 'received'
        CHECK(status IN ('received','contacted','resolved','closed')),
        created_at TEXT NOT NULL, updated_at TEXT NOT NULL,
        FOREIGN KEY(medicine_id) REFERENCES medicines(id),
        FOREIGN KEY(facility_id) REFERENCES facilities(id),
        FOREIGN KEY(patient_user_id) REFERENCES users(id))""")
    conn.execute("CREATE INDEX IF NOT EXISTS idx_stock_latest ON medicine_stock_reports(medicine_id, facility_id, reported_at DESC, id DESC)")
    conn.execute("CREATE INDEX IF NOT EXISTS idx_access_requests_status ON medicine_access_requests(status, created_at DESC)")
    seed_medicine_catalogue(conn)


# Common generic medicine names for catalogue search. This is a name directory only:
# it intentionally contains no doses, treatment advice, or prescribing recommendations.
COMMON_MEDICINES = (
    "Abacavir", "Acetazolamide", "Acetylcysteine", "Aciclovir", "Acyclovir",
    "Albendazole", "Allopurinol", "Amitriptyline", "Amlodipine", "Amoxicillin",
    "Amoxicillin + Clavulanic acid", "Artemether + Lumefantrine", "Aspirin",
    "Atorvastatin", "Azathioprine", "Azithromycin", "Baclofen", "Beclometasone",
    "Benzathine benzylpenicillin", "Benzylpenicillin", "Betamethasone",
    "Bisacodyl", "Budesonide", "Calamine", "Calcium carbonate", "Calcium gluconate",
    "Captopril", "Carbamazepine", "Cefalexin", "Cefixime", "Cefotaxime",
    "Ceftriaxone", "Cefuroxime", "Cetirizine", "Chloramphenicol",
    "Chlorhexidine", "Chloroquine", "Ciprofloxacin", "Clarithromycin",
    "Clindamycin", "Clotrimazole", "Codeine", "Co-trimoxazole", "Dexamethasone",
    "Diazepam", "Diclofenac", "Dicyclomine", "Digoxin", "Dihydroartemisinin + Piperaquine",
    "Docusate sodium", "Doxycycline", "Enalapril", "Enoxaparin", "Erythromycin",
    "Ethambutol", "Ferrous fumarate", "Ferrous sulfate", "Fluconazole",
    "Fluoxetine", "Folic acid", "Furosemide", "Gentamicin", "Glibenclamide",
    "Gliclazide", "Glucose", "Haloperidol", "Heparin", "Hydralazine",
    "Hydrochlorothiazide", "Hydrocortisone", "Ibuprofen", "Insulin",
    "Ipratropium bromide", "Iron + Folic acid", "Isoniazid", "Labetalol",
    "Lactulose", "Lamivudine", "Lamotrigine", "Levetiracetam", "Levothyroxine",
    "Lidocaine", "Loperamide", "Loratadine", "Losartan", "Magnesium sulfate",
    "Mebendazole", "Metformin", "Methyldopa", "Metoclopramide", "Metronidazole",
    "Miconazole", "Misoprostol", "Morphine", "Multivitamin", "Naproxen",
    "Nevirapine", "Nifedipine", "Nitrofurantoin", "Nystatin", "Omeprazole",
    "Ondansetron", "Oral rehydration salts", "Oxytocin", "Paracetamol",
    "Penicillin V", "Phenobarbital", "Phenytoin", "Phytomenadione (Vitamin K)",
    "Potassium chloride", "Prednisolone", "Prednisone", "Propranolol",
    "Ranitidine", "Rifampicin", "Rifampicin + Isoniazid", "Salbutamol",
    "Sodium bicarbonate", "Sodium chloride", "Spironolactone", "Sulfadoxine + Pyrimethamine",
    "Tenofovir", "Tetanus toxoid vaccine", "Thiamine (Vitamin B1)",
    "Tranexamic acid", "Trimethoprim", "Valproic acid", "Vitamin A",
    "Vitamin B complex", "Vitamin C", "Vitamin D", "Zinc sulfate"
)


def seed_medicine_catalogue(conn):
    now = datetime.now().isoformat(timespec="seconds")
    conn.executemany(
        """INSERT OR IGNORE INTO medicines
           (name, description, access_note, is_active, created_at, updated_at)
           VALUES (?, 'Generic medicine name', '', 1, ?, ?)""",
        [(name, now, now) for name in COMMON_MEDICINES],
    )


def get_or_create_medicine(conn, name):
    """Resolve an existing medicine case-insensitively or add the provider's new name."""
    clean_name = " ".join((name or "").strip().split())
    if not clean_name:
        raise ValueError("Enter a medicine name.")
    if len(clean_name) > 120:
        raise ValueError("Medicine name must be 120 characters or fewer.")
    existing = conn.execute(
        "SELECT id FROM medicines WHERE lower(name)=lower(?) AND is_active=1",
        (clean_name,),
    ).fetchone()
    if existing:
        return existing["id"] if hasattr(existing, "keys") else existing[0]
    return create_medicine(conn, {"name": clean_name})


def list_medicines(conn, *, active_only=True):
    sql = "SELECT * FROM medicines" + (" WHERE is_active=1" if active_only else "") + " ORDER BY name"
    return [dict(r) for r in conn.execute(sql).fetchall()]

def catalogue(conn):
    return [dict(r) for r in conn.execute("""
        SELECT m.id, m.name, m.description, m.access_note, f.id AS facility_id,
               f.name AS facility, f.location,
               COALESCE(s.availability, 'unknown') AS availability,
               COALESCE(s.quantity_note, '') AS quantity_note,
               s.reported_at
        FROM medicines m CROSS JOIN facilities f
        LEFT JOIN medicine_stock_reports s ON s.id=(
            SELECT sr.id FROM medicine_stock_reports sr
            WHERE sr.medicine_id=m.id AND sr.facility_id=f.id
            ORDER BY sr.reported_at DESC, sr.id DESC LIMIT 1)
        WHERE m.is_active=1 AND f.is_active=1
        ORDER BY m.name, f.name
    """).fetchall()]

def create_medicine(conn, data):
    name = (data.get("name") or "").strip()
    if not name:
        raise ValueError("Medicine name is required.")
    now = datetime.now().isoformat(timespec="seconds")
    cur = conn.execute("""INSERT INTO medicines(name, description, access_note, created_at, updated_at)
        VALUES (?, ?, ?, ?, ?)""", (name, (data.get("description") or "").strip(),
        (data.get("access_note") or "").strip(), now, now))
    return cur.lastrowid


def update_medicine(conn, medicine_id, data):
    name = (data.get("name") or "").strip()
    if not name:
        raise ValueError("Medicine name is required.")
    active = 1 if str(data.get("is_active", "1")).lower() not in ("0", "false", "off") else 0
    cur = conn.execute("""UPDATE medicines SET name=?, description=?, access_note=?,
        is_active=?, updated_at=? WHERE id=?""",
        (name, (data.get("description") or "").strip(),
         (data.get("access_note") or "").strip(), active,
         datetime.now().isoformat(timespec="seconds"), medicine_id))
    return cur.rowcount == 1

def delete_medicine(conn, medicine_id):
    # Archive instead of deleting; stock reports and enquiries retain their history.
    cur = conn.execute("UPDATE medicines SET is_active=0, updated_at=? WHERE id=?",
        (datetime.now().isoformat(timespec="seconds"), medicine_id))
    return cur.rowcount == 1

def report_availability(conn, medicine_id, facility_id, availability, quantity_note="", reported_by=None):
    if availability not in ("reported_available", "reported_unavailable", "unknown"):
        raise ValueError("Availability must be reported_available, reported_unavailable or unknown.")
    if not conn.execute("SELECT 1 FROM medicines WHERE id=? AND is_active=1", (medicine_id,)).fetchone():
        raise ValueError("Medicine not found.")
    if not conn.execute("SELECT 1 FROM facilities WHERE id=? AND is_active=1", (facility_id,)).fetchone():
        raise ValueError("Facility not found.")
    cur = conn.execute("""INSERT INTO medicine_stock_reports
        (medicine_id, facility_id, availability, quantity_note, reported_by, reported_at)
        VALUES (?, ?, ?, ?, ?, ?)""",
        (medicine_id, facility_id, availability, (quantity_note or "").strip()[:250],
         reported_by, datetime.now().isoformat(timespec="seconds")))
    return cur.lastrowid

def create_access_request(conn, medicine_id, facility_id, patient_user_id, note=""):
    for table, ident in (("medicines", medicine_id), ("facilities", facility_id)):
        active = " AND is_active=1"
        if not conn.execute(f"SELECT 1 FROM {table} WHERE id=?{active}", (ident,)).fetchone():
            raise ValueError("Selected medicine or facility is unavailable.")
    now = datetime.now().isoformat(timespec="seconds")
    cur = conn.execute("""INSERT INTO medicine_access_requests
        (medicine_id, facility_id, patient_user_id, note, created_at, updated_at)
        VALUES (?, ?, ?, ?, ?, ?)""",
        (medicine_id, facility_id, patient_user_id, (note or "").strip()[:500], now, now))
    return cur.lastrowid

def list_access_requests(conn, *, patient_user_id=None):
    where, args = (" WHERE r.patient_user_id=?", [patient_user_id]) if patient_user_id is not None else ("", [])
    return [dict(r) for r in conn.execute("""
        SELECT r.*, m.name AS medicine, f.name AS facility, u.username
        FROM medicine_access_requests r JOIN medicines m ON m.id=r.medicine_id
        JOIN facilities f ON f.id=r.facility_id JOIN users u ON u.id=r.patient_user_id
    """ + where + " ORDER BY r.created_at DESC, r.id DESC", args).fetchall()]

def update_request_status(conn, request_id, status):
    if status not in ("received", "contacted", "resolved", "closed"):
        raise ValueError("Invalid request status.")
    cur = conn.execute("UPDATE medicine_access_requests SET status=?, updated_at=? WHERE id=?",
        (status, datetime.now().isoformat(timespec="seconds"), request_id))
    return cur.rowcount == 1
