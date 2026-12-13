"""
Smart Local Skill-Based Job Matching Platform for Blue Collar Workers
----------------------------------------------------------------------
Full-stack web app: Python (Flask) + SQL (SQLite) + HTML/CSS/JavaScript.

Run:
    pip install -r requirements.txt
    python app.py
Then open http://127.0.0.1:5000 in your browser.
"""

import os
import json
import queue
import threading
import sqlite3
from datetime import datetime

# Load a local .env file if present (DATABASE_URL, SECRET_KEY). This makes a
# permanent database setting "stick" across every terminal session, instead
# of having to re-type an environment variable each time VS Code is reopened.
try:
    from dotenv import load_dotenv
    load_dotenv()
except ImportError:
    pass

from flask import (
    Flask, render_template, request, redirect, url_for,
    session, flash, jsonify, g, Response, stream_with_context
)
from werkzeug.security import generate_password_hash, check_password_hash

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
DATABASE = os.path.join(BASE_DIR, "skillmatch.db")
SCHEMA_SQLITE = os.path.join(BASE_DIR, "schema.sql")
SCHEMA_POSTGRES = os.path.join(BASE_DIR, "schema_postgres.sql")

# If a DATABASE_URL is set (Render/Railway/Heroku-style Postgres add-on),
# use PostgreSQL so data survives restarts/redeploys. Otherwise (plain local
# "python app.py") fall back to a zero-setup local SQLite file -- nothing
# changes for local development.
DATABASE_URL = os.environ.get("DATABASE_URL")
USE_POSTGRES = bool(DATABASE_URL)

if USE_POSTGRES:
    try:
        import psycopg2
        import psycopg2.extras
    except ImportError as exc:
        raise RuntimeError(
            "DATABASE_URL is set but psycopg2 is not installed. "
            "Install with: pip install -r requirements-prod.txt"
        ) from exc
    # Render gives URLs starting with postgres://; psycopg2 wants postgresql://
    if DATABASE_URL.startswith("postgres://"):
        DATABASE_URL = DATABASE_URL.replace("postgres://", "postgresql://", 1)

app = Flask(__name__)
app.secret_key = os.environ.get("SECRET_KEY", "change-this-secret-key-in-production")
if USE_POSTGRES and app.secret_key == "change-this-secret-key-in-production":
    # Public deployment: a publicly known secret key would let anyone forge logins.
    raise RuntimeError("Set a long random SECRET_KEY environment variable before going public.")
app.config.update(
    SESSION_COOKIE_HTTPONLY=True,
    SESSION_COOKIE_SAMESITE="Lax",
    SESSION_COOKIE_SECURE=bool(os.environ.get("RENDER")),  # HTTPS-only cookie on Render
)


# ---------------------------------------------------------------------
# Real-time layer (Server-Sent Events)
# ---------------------------------------------------------------------
# Pure-Flask real-time push: no extra packages, no external services.
# Every browser tab opens one long-lived GET /stream connection. The
# server keeps a small in-memory queue per connection and drops a JSON
# message into it whenever something relevant happens (a job posted, an
# application received, a status change). The browser listens with the
# built-in EventSource API and updates the page instantly, no refresh.
_subscribers = {}          # channel -> list[queue.Queue]
_subscribers_lock = threading.Lock()


def _subscribe(channels):
    """One shared queue fed by every channel in `channels`, so a single
    blocking get() on this queue wakes up for a message on ANY of them
    (e.g. both the public job-board channel and a private user channel)."""
    q = queue.Queue()
    with _subscribers_lock:
        for channel in channels:
            _subscribers.setdefault(channel, []).append(q)
    return q


def _unsubscribe(channels, q):
    with _subscribers_lock:
        for channel in channels:
            if channel in _subscribers and q in _subscribers[channel]:
                _subscribers[channel].remove(q)
                if not _subscribers[channel]:
                    del _subscribers[channel]


def broadcast(channel, event, data):
    """Push a real-time event to every browser tab currently subscribed to `channel`."""
    with _subscribers_lock:
        listeners = list(_subscribers.get(channel, []))
    for q in listeners:
        q.put((event, data))


# ---------------------------------------------------------------------
# Database helpers
# ---------------------------------------------------------------------
# Both branches expose the same interface (get_db, query_db, execute_db)
# so every route below is written once and works against either database.
# Rows always support dict-style access (row["column"]) either way.
def get_db():
    if "db" not in g:
        if USE_POSTGRES:
            g.db = psycopg2.connect(DATABASE_URL)
        else:
            g.db = sqlite3.connect(DATABASE)
            g.db.row_factory = sqlite3.Row
            g.db.execute("PRAGMA foreign_keys = ON")
    return g.db


@app.teardown_appcontext
def close_db(exception=None):
    db = g.pop("db", None)
    if db is not None:
        db.close()


def _cursor(db):
    if USE_POSTGRES:
        return db.cursor(cursor_factory=psycopg2.extras.RealDictCursor)
    return db.cursor()


def _tables_exist():
    """True if the schema has already been created -- used so a restart or
    redeploy never re-runs the DROP-TABLE schema script against a database
    that already has real data in it."""
    if USE_POSTGRES:
        with app.app_context():
            db = get_db()
            cur = db.cursor()
            cur.execute(
                "SELECT EXISTS (SELECT FROM information_schema.tables WHERE table_name = 'users')"
            )
            exists = cur.fetchone()[0]
            cur.close()
            return exists
    return os.path.exists(DATABASE)


def init_db():
    with app.app_context():
        db = get_db()
        schema_path = SCHEMA_POSTGRES if USE_POSTGRES else SCHEMA_SQLITE
        with open(schema_path, "r", encoding="utf-8") as f:
            script = f.read()
        cur = db.cursor()
        if USE_POSTGRES:
            cur.execute(script)
        else:
            db.executescript(script)
        db.commit()
        cur.close()


def query_db(query, args=(), one=False):
    if USE_POSTGRES:
        query = query.replace("?", "%s")
    db = get_db()
    cur = _cursor(db)
    cur.execute(query, args)
    rv = cur.fetchall()
    cur.close()
    return (rv[0] if rv else None) if one else rv


def execute_db(query, args=()):
    if USE_POSTGRES:
        query = query.replace("?", "%s")
    db = get_db()
    cur = _cursor(db)
    cur.execute(query, args)
    last_id = None
    if query.strip().upper().startswith("INSERT"):
        if USE_POSTGRES:
            id_cur = db.cursor()
            id_cur.execute("SELECT LASTVAL()")
            last_id = id_cur.fetchone()[0]
            id_cur.close()
        else:
            last_id = cur.lastrowid
    db.commit()
    cur.close()
    return last_id


# ---------------------------------------------------------------------
# Auth helpers
# ---------------------------------------------------------------------
def current_user():
    if "user_id" not in session:
        return None
    return query_db("SELECT * FROM users WHERE id = ?", (session["user_id"],), one=True)


def login_required(role=None):
    def decorator(f):
        from functools import wraps

        @wraps(f)
        def wrapped(*args, **kwargs):
            user = current_user()
            if user is None:
                flash("Please login to continue.", "error")
                return redirect(url_for("login"))
            if role and user["role"] != role:
                flash("You are not authorized to view that page.", "error")
                return redirect(url_for("dashboard"))
            return f(*args, **kwargs)
        return wrapped
    return decorator


@app.context_processor
def inject_user():
    return {"current_user": current_user()}


# ---------------------------------------------------------------------
# Matching engine
# ---------------------------------------------------------------------
def get_worker_skill_ids(worker_id):
    rows = query_db("SELECT skill_id FROM worker_skills WHERE worker_id = ?", (worker_id,))
    return {r["skill_id"] for r in rows}


def get_job_skill_ids(job_id):
    rows = query_db("SELECT skill_id FROM job_skills WHERE job_id = ?", (job_id,))
    return {r["skill_id"] for r in rows}


def match_score(worker_skill_ids, job_skill_ids, worker_location, job_location):
    """Simple, explainable scoring: skill overlap dominates, same-location gives a bonus."""
    if not job_skill_ids:
        overlap = 0
        total = 1
    else:
        overlap = len(worker_skill_ids & job_skill_ids)
        total = len(job_skill_ids)
    skill_pct = (overlap / total) * 100 if total else 0
    location_bonus = 20 if worker_location.strip().lower() == job_location.strip().lower() else 0
    score = round(min(100, skill_pct * 0.8 + location_bonus))
    return score, overlap, total


def get_matched_jobs_for_worker(worker):
    worker_skill_ids = get_worker_skill_ids(worker["id"])
    jobs = query_db(
        """SELECT j.*, u.full_name AS employer_name
           FROM jobs j JOIN users u ON j.employer_id = u.id
           WHERE j.status = 'open'
           ORDER BY j.created_at DESC"""
    )
    results = []
    for job in jobs:
        job_skill_ids = get_job_skill_ids(job["id"])
        score, overlap, total = match_score(worker_skill_ids, job_skill_ids, worker["location"], job["location"])
        skills = query_db(
            """SELECT s.name FROM job_skills js JOIN skills s ON js.skill_id = s.id
               WHERE js.job_id = ?""", (job["id"],)
        )
        results.append({
            "job": job,
            "score": score,
            "overlap": overlap,
            "total": total,
            "skills": [s["name"] for s in skills],
        })
    results.sort(key=lambda r: r["score"], reverse=True)
    return results


def get_matched_workers_for_job(job):
    job_skill_ids = get_job_skill_ids(job["id"])
    workers = query_db("SELECT * FROM users WHERE role = 'worker'")
    results = []
    for worker in workers:
        worker_skill_ids = get_worker_skill_ids(worker["id"])
        if not worker_skill_ids:
            continue
        score, overlap, total = match_score(worker_skill_ids, job_skill_ids, worker["location"], job["location"])
        if score <= 0:
            continue
        skills = query_db(
            """SELECT s.name FROM worker_skills ws JOIN skills s ON ws.skill_id = s.id
               WHERE ws.worker_id = ?""", (worker["id"],)
        )
        applied = query_db(
            "SELECT id, status FROM applications WHERE job_id = ? AND worker_id = ?",
            (job["id"], worker["id"]), one=True
        )
        results.append({
            "worker": worker,
            "score": score,
            "skills": [s["name"] for s in skills],
            "applied": applied["status"] if applied else None,
            "application_id": applied["id"] if applied else None,
        })
    results.sort(key=lambda r: r["score"], reverse=True)
    return results


# ---------------------------------------------------------------------
# Real-time stream endpoint
# ---------------------------------------------------------------------
@app.route("/stream")
def stream():
    """
    Server-Sent Events endpoint. Every page keeps this connection open in
    the background. It always listens on the shared 'public' channel (new
    job postings, for the live job board) and, if logged in, also on a
    private per-user channel (new applications for employers, application
    status updates for workers).
    """
    user_id = session.get("user_id")
    channels = ["public"]
    if user_id:
        channels.append(f"user_{user_id}")

    q = _subscribe(channels)

    def gen():
        try:
            yield "retry: 3000\n\n"
            while True:
                try:
                    event, data = q.get(timeout=15)
                    yield f"event: {event}\ndata: {json.dumps(data)}\n\n"
                except queue.Empty:
                    yield ": keep-alive\n\n"
        except GeneratorExit:
            pass
        finally:
            _unsubscribe(channels, q)

    return Response(
        stream_with_context(gen()),
        mimetype="text/event-stream",
        headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"},
    )


# ---------------------------------------------------------------------
# Public routes
# ---------------------------------------------------------------------
@app.route("/")
def index():
    stats = {
        "workers": query_db("SELECT COUNT(*) c FROM users WHERE role='worker'", one=True)["c"],
        "employers": query_db("SELECT COUNT(*) c FROM users WHERE role='employer'", one=True)["c"],
        "open_jobs": query_db("SELECT COUNT(*) c FROM jobs WHERE status='open'", one=True)["c"],
    }
    recent_jobs = query_db(
        """SELECT j.*, u.full_name AS employer_name FROM jobs j
           JOIN users u ON j.employer_id = u.id
           WHERE j.status = 'open' ORDER BY j.created_at DESC LIMIT 6"""
    )
    return render_template("index.html", stats=stats, recent_jobs=recent_jobs)


@app.route("/register", methods=["GET", "POST"])
def register():
    existing_user = current_user()
    if existing_user:
        flash(f"You are already logged in as {existing_user['full_name']}. "
              "Logout first to create another account (or use a private window).", "error")
        return redirect(url_for("dashboard"))
    all_skills = query_db("SELECT * FROM skills ORDER BY name")
    if request.method == "POST":
        username = request.form["username"].strip()
        password = request.form["password"]
        role = request.form["role"]
        full_name = request.form["full_name"].strip()
        phone = request.form.get("phone", "").strip()
        location = request.form["location"].strip()
        bio = request.form.get("bio", "").strip()

        if not username or not password or not full_name or not location:
            flash("Please fill all required fields.", "error")
            return render_template("register.html", all_skills=all_skills, form=request.form)

        existing = query_db("SELECT id FROM users WHERE username = ?", (username,), one=True)
        if existing:
            flash("Username already taken. Choose another.", "error")
            return render_template("register.html", all_skills=all_skills, form=request.form)

        user_id = execute_db(
            """INSERT INTO users (username, password_hash, role, full_name, phone, location, bio)
               VALUES (?, ?, ?, ?, ?, ?, ?)""",
            (username, generate_password_hash(password), role, full_name, phone, location, bio),
        )

        if role == "worker":
            skill_ids = request.form.getlist("skills")
            for sid in skill_ids:
                exp = request.form.get(f"exp_{sid}", 0) or 0
                execute_db(
                    "INSERT INTO worker_skills (worker_id, skill_id, experience_years) VALUES (?, ?, ?)",
                    (user_id, sid, exp),
                )

        session["user_id"] = user_id
        flash("Account created! Welcome to SkillMatch.", "success")
        return redirect(url_for("dashboard"))

    return render_template("register.html", all_skills=all_skills, form={})


@app.route("/login", methods=["GET", "POST"])
def login():
    if request.method == "POST":
        username = request.form["username"].strip()
        password = request.form["password"]
        user = query_db("SELECT * FROM users WHERE username = ?", (username,), one=True)
        if user and check_password_hash(user["password_hash"], password):
            session["user_id"] = user["id"]
            flash(f"Welcome back, {user['full_name']}!", "success")
            return redirect(url_for("dashboard"))
        flash("Invalid username or password.", "error")
    return render_template("login.html")


@app.route("/logout")
def logout():
    session.clear()
    flash("Logged out successfully.", "success")
    return redirect(url_for("index"))


# ---------------------------------------------------------------------
# Dashboard router
# ---------------------------------------------------------------------
@app.route("/dashboard")
@login_required()
def dashboard():
    user = current_user()
    if user["role"] == "worker":
        return redirect(url_for("worker_dashboard"))
    return redirect(url_for("employer_dashboard"))


# ---------------------------------------------------------------------
# Worker routes
# ---------------------------------------------------------------------
@app.route("/worker/dashboard")
@login_required(role="worker")
def worker_dashboard():
    worker = current_user()
    matches = get_matched_jobs_for_worker(worker)
    my_apps = query_db(
        """SELECT a.*, j.title, j.location, j.pay_rate, j.pay_type
           FROM applications a JOIN jobs j ON a.job_id = j.id
           WHERE a.worker_id = ? ORDER BY a.applied_at DESC""",
        (worker["id"],),
    )
    return render_template("worker_dashboard.html", matches=matches, my_apps=my_apps)


@app.route("/worker/profile", methods=["GET", "POST"])
@login_required(role="worker")
def worker_profile():
    worker = current_user()
    all_skills = query_db("SELECT * FROM skills ORDER BY name")
    my_skill_rows = query_db(
        "SELECT skill_id, experience_years FROM worker_skills WHERE worker_id = ?", (worker["id"],)
    )
    my_skills = {r["skill_id"]: r["experience_years"] for r in my_skill_rows}

    if request.method == "POST":
        execute_db(
            "UPDATE users SET full_name=?, phone=?, location=?, bio=? WHERE id=?",
            (request.form["full_name"], request.form.get("phone", ""),
             request.form["location"], request.form.get("bio", ""), worker["id"]),
        )
        execute_db("DELETE FROM worker_skills WHERE worker_id = ?", (worker["id"],))
        for sid in request.form.getlist("skills"):
            exp = request.form.get(f"exp_{sid}", 0) or 0
            execute_db(
                "INSERT INTO worker_skills (worker_id, skill_id, experience_years) VALUES (?, ?, ?)",
                (worker["id"], sid, exp),
            )
        flash("Profile updated.", "success")
        return redirect(url_for("worker_profile"))

    return render_template("worker_profile.html", worker=worker, all_skills=all_skills, my_skills=my_skills)


@app.route("/api/apply/<int:job_id>", methods=["POST"])
@login_required(role="worker")
def api_apply(job_id):
    worker = current_user()
    job = query_db("SELECT * FROM jobs WHERE id = ?", (job_id,), one=True)
    if job is None or job["status"] != "open":
        return jsonify({"ok": False, "message": "This job is not available."}), 400
    existing = query_db(
        "SELECT id FROM applications WHERE job_id=? AND worker_id=?", (job_id, worker["id"]), one=True
    )
    if existing:
        return jsonify({"ok": False, "message": "You already applied to this job."}), 400
    execute_db(
        "INSERT INTO applications (job_id, worker_id) VALUES (?, ?)", (job_id, worker["id"])
    )

    applicant_count = query_db(
        "SELECT COUNT(*) c FROM applications WHERE job_id = ?", (job_id,), one=True
    )["c"]
    broadcast(
        f"user_{job['employer_id']}",
        "new_application",
        {
            "job_id": job_id,
            "job_title": job["title"],
            "worker_name": worker["full_name"],
            "applicant_count": applicant_count,
        },
    )
    return jsonify({"ok": True, "message": "Application sent!"})


# ---------------------------------------------------------------------
# Employer routes
# ---------------------------------------------------------------------
@app.route("/employer/dashboard")
@login_required(role="employer")
def employer_dashboard():
    employer = current_user()
    jobs = query_db(
        """SELECT j.*,
             (SELECT COUNT(*) FROM applications a WHERE a.job_id = j.id) AS applicant_count
           FROM jobs j WHERE j.employer_id = ? ORDER BY j.created_at DESC""",
        (employer["id"],),
    )
    return render_template("employer_dashboard.html", jobs=jobs)


@app.route("/employer/post_job", methods=["GET", "POST"])
@login_required(role="employer")
def post_job():
    employer = current_user()
    all_skills = query_db("SELECT * FROM skills ORDER BY name")
    if request.method == "POST":
        title = request.form["title"].strip()
        description = request.form["description"].strip()
        location = request.form.get("location") or employer["location"]
        pay_rate = request.form["pay_rate"]
        pay_type = request.form["pay_type"]
        skill_ids = request.form.getlist("skills")

        if not title or not description or not pay_rate or not skill_ids:
            flash("Please fill all required fields and pick at least one skill.", "error")
            return render_template("post_job.html", all_skills=all_skills, form=request.form)

        job_id = execute_db(
            """INSERT INTO jobs (employer_id, title, description, location, pay_rate, pay_type)
               VALUES (?, ?, ?, ?, ?, ?)""",
            (employer["id"], title, description, location, pay_rate, pay_type),
        )
        for sid in skill_ids:
            execute_db("INSERT INTO job_skills (job_id, skill_id) VALUES (?, ?)", (job_id, sid))

        broadcast(
            "public",
            "new_job",
            {
                "job_id": job_id,
                "title": title,
                "location": location,
                "pay_rate": pay_rate,
                "pay_type": pay_type,
                "employer_name": employer["full_name"],
            },
        )

        flash("Job posted! Matching workers are being ranked for you.", "success")
        return redirect(url_for("job_applicants", job_id=job_id))

    return render_template("post_job.html", all_skills=all_skills, form={})


@app.route("/employer/job/<int:job_id>/applicants")
@login_required(role="employer")
def job_applicants(job_id):
    employer = current_user()
    job = query_db("SELECT * FROM jobs WHERE id = ? AND employer_id = ?", (job_id, employer["id"]), one=True)
    if job is None:
        flash("Job not found.", "error")
        return redirect(url_for("employer_dashboard"))
    matched_workers = get_matched_workers_for_job(job)
    job_skills = query_db(
        "SELECT s.name FROM job_skills js JOIN skills s ON js.skill_id = s.id WHERE js.job_id=?", (job_id,)
    )
    return render_template(
        "job_applicants.html", job=job, matched_workers=matched_workers,
        job_skills=[s["name"] for s in job_skills]
    )


@app.route("/api/application/<int:app_id>/status", methods=["POST"])
@login_required(role="employer")
def api_update_application_status(app_id):
    new_status = request.json.get("status")
    if new_status not in ("accepted", "rejected", "pending"):
        return jsonify({"ok": False, "message": "Invalid status."}), 400

    row = query_db(
        """SELECT a.*, j.employer_id, j.id as job_id FROM applications a
           JOIN jobs j ON a.job_id = j.id WHERE a.id = ?""", (app_id,), one=True
    )
    if row is None or row["employer_id"] != current_user()["id"]:
        return jsonify({"ok": False, "message": "Not authorized."}), 403

    execute_db("UPDATE applications SET status=? WHERE id=?", (new_status, app_id))

    job = query_db("SELECT title FROM jobs WHERE id = ?", (row["job_id"],), one=True)
    broadcast(
        f"user_{row['worker_id']}",
        "application_status",
        {
            "application_id": app_id,
            "job_id": row["job_id"],
            "job_title": job["title"] if job else "",
            "status": new_status,
        },
    )
    return jsonify({"ok": True, "message": f"Marked as {new_status}."})


@app.route("/employer/job/<int:job_id>/close", methods=["POST"])
@login_required(role="employer")
def close_job(job_id):
    employer = current_user()
    job = query_db("SELECT * FROM jobs WHERE id=? AND employer_id=?", (job_id, employer["id"]), one=True)
    if job:
        execute_db("UPDATE jobs SET status='closed' WHERE id=?", (job_id,))
        flash("Job closed.", "success")
    return redirect(url_for("employer_dashboard"))


# ---------------------------------------------------------------------
# Shared: browse & search jobs (AJAX live filter)
# ---------------------------------------------------------------------
@app.route("/jobs")
def browse_jobs():
    all_skills = query_db("SELECT * FROM skills ORDER BY name")
    return render_template("jobs.html", all_skills=all_skills)


@app.route("/api/jobs/search")
def api_jobs_search():
    q = request.args.get("q", "").strip().lower()
    location = request.args.get("location", "").strip().lower()
    skill_id = request.args.get("skill_id", "").strip()

    sql = """SELECT j.*, u.full_name AS employer_name FROM jobs j
              JOIN users u ON j.employer_id = u.id WHERE j.status='open'"""
    params = []
    if q:
        sql += " AND (LOWER(j.title) LIKE ? OR LOWER(j.description) LIKE ?)"
        params += [f"%{q}%", f"%{q}%"]
    if location:
        sql += " AND LOWER(j.location) LIKE ?"
        params.append(f"%{location}%")
    if skill_id:
        sql += " AND j.id IN (SELECT job_id FROM job_skills WHERE skill_id = ?)"
        params.append(skill_id)
    sql += " ORDER BY j.created_at DESC"

    jobs = query_db(sql, params)
    out = []
    for job in jobs:
        skills = query_db(
            "SELECT s.name FROM job_skills js JOIN skills s ON js.skill_id=s.id WHERE js.job_id=?",
            (job["id"],),
        )
        out.append({
            "id": job["id"], "title": job["title"], "description": job["description"],
            "location": job["location"], "pay_rate": job["pay_rate"], "pay_type": job["pay_type"],
            "employer_name": job["employer_name"], "skills": [s["name"] for s in skills],
            "created_at": job["created_at"],
        })
    return jsonify(out)


@app.route("/job/<int:job_id>")
def job_detail(job_id):
    job = query_db(
        """SELECT j.*, u.full_name AS employer_name, u.phone AS employer_phone
           FROM jobs j JOIN users u ON j.employer_id = u.id WHERE j.id = ?""", (job_id,), one=True
    )
    if job is None:
        flash("Job not found.", "error")
        return redirect(url_for("browse_jobs"))
    skills = query_db(
        "SELECT s.name FROM job_skills js JOIN skills s ON js.skill_id=s.id WHERE js.job_id=?", (job_id,)
    )
    already_applied = None
    score = None
    user = current_user()
    if user and user["role"] == "worker":
        already_applied = query_db(
            "SELECT status FROM applications WHERE job_id=? AND worker_id=?",
            (job_id, user["id"]), one=True
        )
        worker_skill_ids = get_worker_skill_ids(user["id"])
        job_skill_ids = get_job_skill_ids(job_id)
        score, overlap, total = match_score(worker_skill_ids, job_skill_ids, user["location"], job["location"])
    return render_template(
        "job_detail.html", job=job, skills=[s["name"] for s in skills],
        already_applied=already_applied, score=score
    )


# ---------------------------------------------------------------------
# Entry point
# ---------------------------------------------------------------------
# Create the database schema on first import too (not just when run
# directly), so a production server like gunicorn -- which imports this
# module and never executes the __main__ block below -- still gets a
# working database. Guarded by _tables_exist() so a restart/redeploy on
# Postgres never re-runs the schema (which would wipe real data).
if not _tables_exist():
    init_db()

if __name__ == "__main__":
    # threaded=True is required: the /stream endpoint (real-time updates)
    # holds a connection open per tab, so the server needs to handle many
    # requests concurrently instead of one at a time.
    app.run(debug=True, host="127.0.0.1", port=5000, threaded=True)
