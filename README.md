# MamaCare – Backend Build Plan (Hackathon)

> **Rule: respect role ownership and coordinate shared-file changes through a PR.** Each role may update the frontend files required for its feature, but must avoid overwriting another role's work.

---

## 1. What already works (do not rebuild)

In `app.py`:
- Flask app + SQLite (`mamacare.db`)
- `init_db()` creates `appointments` table + inserts demo data on first run
- Appointment create (`POST /appointments`), list, and status update (`POST /provider/appointment/<id>/status`)
- Hardcoded `FACILITIES` list + `/facilities` route
- Hardcoded `ARTICLES` list + `/library` + `/library/<id>` routes
- Session role switch via `/choose-role/<role>` (`patient` | `provider`)
- Patient dashboard (`/patient`): shows 5 upcoming appointments
- Provider dashboard (`/provider`): all appointments + counts (total/pending/confirmed)

---

## 2. What needs to be built (6 roles, no overlap)

| Role | Backend responsibility | Files to touch |
|------|------------------------|----------------|
| **A — Auth & Users** | Login/signup, password hashing, patient & provider user tables, session-based auth, `@login_required` decorator | New `auth.py` or routes in `app.py`; `users` table in schema |
| **B — Appointments** | Link appointments to a patient user, cancel, reschedule, search/filter by date/status/facility | `appointments` table changes; routes in `app.py` |
| **C — Notifications** | Email/SMS reminder on booking + status change alerts | New `notifications.py`; email/SMS provider config |
| **D — Facility & Content** | Replace hardcoded `FACILITIES`/`ARTICLES` with DB tables + admin CRUD | New `facilities`, `articles` tables; admin routes |
| **E — Provider Analytics** | Appointment trends, no-show rate, facility load, provider workload stats | New `analytics.py`; aggregate SQL queries |
| **F — Track Feature** | Pick one track feature: AI risk scoring (Track 1), IoT/automated reminders (Track 2), wearable vitals input (Track 3), or drug-access tooling (Track 4) | New module; schema additions |

**Owner is the only person who edits their files.** Cross-role changes go through a PR.

---

## 3. Exact setup steps (everyone runs this once)

```powershell
# 1. Clone (MathewTech254 already has write access — no fork needed)
git clone https://github.com/Her-sketch/mamacare.git
cd mamacare

# 2. Set your git identity (so commits are attributed correctly)
git config user.name "YourGitHubUsername"
git config user.email "you@example.com"

# 3. Create virtual environment
py -m venv venv
.\venv\Scripts\Activate.ps1

# 4. Install dependencies
python -m pip install -r requirements.txt

# 5. Run to verify it works locally
python app.py
# Open http://127.0.0.1:5000
```

---

## 4. Git workflow (avoid conflicts)

**Never push directly to `main`.** Everyone works on their own feature branch.

```powershell
# Start a new feature (example: Role A auth)
git checkout main
git pull origin main
git checkout -b feat/auth-users   # use your role name: feat/auth, feat/appointments, etc.

# Do your work, test locally, then:
git add .
git commit -m "feat: add user registration and login"
git push origin feat/auth-users
```

Then open a Pull Request on GitHub:
- Compare: your feature branch → `main`
- Assign one teammate to review
- Merge only after review passes

**If two people need to touch `app.py`:**
- The person whose PR merges first wins; the other rebases:
```powershell
git checkout main
git pull origin main
git checkout feat/your-branch
git rebase main   # or git merge main
# resolve conflicts, then push again
```

---

## 5. Database schema changes

If your role adds or changes tables:
1. Add the `CREATE TABLE IF NOT EXISTS` block to `init_db()` in `app.py`
2. Add any seed/demo data inside the `if count == 0:` block
3. Document the table in this README under your role section
4. Delete `mamacare.db` locally to recreate from schema (only in development)

Current schema:
```sql
appointments (id, patient_name, contact, facility, visit_type, appointment_date, notes, status, created_at)
```

---

## 6. Definition of done (per role)

- [ ] Feature works locally (`python app.py` runs without errors)
- [ ] Changes stay within the assigned role's scope and do not overwrite another role's work
- [ ] Code committed on a feature branch (not `main`)
- [ ] Pull request opened and reviewed by one teammate
- [ ] PR merged into `main`

---

## 7. Track recommendation

MamaCare fits **Track 4 — Pharmaceutical Innovation and Drug Discovery** (digital tools for medicine access).  
Optional: add **Track 1** AI risk scoring for high-risk pregnancies as Role F's feature.

Decide your track in the team chat, assign Roles A–F, then start with Role A (auth) since everything else depends on users.


### Role C — Notifications (Hosea)

Implemented in `notifications.py` and integrated with appointment creation/status updates in `app.py`.

Notification storage:
```sql
notifications (
  id, appointment_id, recipient_name, recipient_contact, event_type,
  title, message, channel, delivery_status, is_read, created_at,
  read_at, delivered_at, provider_message_id
)
```

- Booking requests create a persistent in-app notification for the patient.
- Appointment status changes create a notification; unchanged statuses do not create duplicates.
- Authenticated notification history is available through `GET /api/notifications`; it uses the verified `session['user_contact']` set by Role A's login flow.
- Mark one as read with `POST /api/notifications/<id>/read` and mark all as read with `POST /api/notifications/read-all`; both use the authenticated session and accept no caller-supplied identity.
- Patient and provider dashboards include a responsive notification centre with unread count, history, per-item read and mark-all-read actions.
- The in-app channel is active. Email, SMS and WhatsApp are represented as extensible delivery channels but require provider credentials/adapters before external messages can be sent.
- The API returns HTTP 401 until Role A's login flow stores the verified user's contact in `session['user_contact']`; this avoids letting a caller read another patient's notification history by changing a query parameter.
- Automated service tests: `python -m unittest discover -s tests -v`.
