"""
Campus Survival Guide - Flask backend
=====================================

Run:
    pip install -r requirements.txt
    python app.py

Then open  http://127.0.0.1:5000  (Flask serves the frontend too, so the
page and the API share one origin and there are no CORS problems).

If you prefer to open frontend/index.html with VS Code Live Server
(http://127.0.0.1:5500), the API still works because CORS is enabled
for the origins listed in ALLOWED_ORIGINS below.
"""

import os
import secrets
import sqlite3
import time
from datetime import datetime
from pathlib import Path
from zoneinfo import ZoneInfo

from flask import Flask, g, jsonify, request, send_from_directory
from werkzeug.exceptions import HTTPException, RequestEntityTooLarge

# --------------------------------------------------------------------------
# Configuration
# --------------------------------------------------------------------------
BASE_DIR = Path(__file__).resolve().parent
FRONTEND_DIR = (BASE_DIR.parent / "frontend").resolve()
UPLOAD_DIR = BASE_DIR / "uploads"
DB_PATH = BASE_DIR / "campus.db"

UPLOAD_DIR.mkdir(exist_ok=True)

# Change this (or set the ADMIN_TOKEN environment variable) before deploying.
ADMIN_TOKEN = os.environ.get("ADMIN_TOKEN", "change-me-admin-token")
CAMPUS_TZ = ZoneInfo(os.environ.get("CAMPUS_TZ", "Asia/Kolkata"))

# Origins allowed to call the API when the page is NOT served by Flask.
ALLOWED_ORIGINS = {
    "http://127.0.0.1:5500",
    "http://localhost:5500",   # VS Code Live Server
    "http://127.0.0.1:5000",
    "http://localhost:5000",
    "http://127.0.0.1:3000",
    "http://localhost:3000",
}

MAX_UPLOAD_BYTES = 5 * 1024 * 1024  # 5 MB photo limit

# Office hours: single source of truth. (opening_h, opening_m, closing_h, closing_m)
# Keep in sync with the table in index.html.
OFFICE_HOURS = {
    "canteenStatus":    ("Canteen",               (8, 0, 18, 0)),
    "libraryStatus":    ("Library",               (7, 0, 23, 0)),
    "adminStatus":      ("Administrative Office", (10, 0, 17, 0)),
    "departmentStatus": ("Department Office",     (10, 0, 18, 0)),
}

# Must match the checkbox ids in the "First Week Checklist" section.
CHECKLIST_ITEMS = {
    "idcard", "timetable", "classroom", "librarycard",
    "bus", "canteenCheck", "labCheck", "contactsCheck",
}

# Allowed image types, detected from file *content* (not just the filename).
IMAGE_SIGNATURES = {
    ".jpg":  lambda b: b.startswith(b"\xff\xd8\xff"),
    ".jpeg": lambda b: b.startswith(b"\xff\xd8\xff"),
    ".png":  lambda b: b.startswith(b"\x89PNG\r\n\x1a\n"),
    ".gif":  lambda b: b.startswith((b"GIF87a", b"GIF89a")),
    ".webp": lambda b: b[:4] == b"RIFF" and b[8:12] == b"WEBP",
}

app = Flask(__name__, static_folder=None)
app.config["MAX_CONTENT_LENGTH"] = MAX_UPLOAD_BYTES + 512 * 1024  # file + form fields


# --------------------------------------------------------------------------
# Database helpers (plain sqlite3, no extra dependencies)
# --------------------------------------------------------------------------
def get_db():
    if "db" not in g:
        g.db = sqlite3.connect(DB_PATH)
        g.db.row_factory = sqlite3.Row
    return g.db


@app.teardown_appcontext
def close_db(_exc):
    db = g.pop("db", None)
    if db is not None:
        db.close()


SCHEMA = """
CREATE TABLE IF NOT EXISTS announcements (
    id          INTEGER PRIMARY KEY AUTOINCREMENT,
    title       TEXT NOT NULL,
    body        TEXT NOT NULL,
    posted_on   TEXT NOT NULL            -- ISO date, YYYY-MM-DD
);

CREATE TABLE IF NOT EXISTS lost_found (
    id            INTEGER PRIMARY KEY AUTOINCREMENT,
    student_name  TEXT NOT NULL,
    student_class TEXT NOT NULL,
    item_name     TEXT NOT NULL,
    description   TEXT NOT NULL,
    phone         TEXT NOT NULL,
    photo_file    TEXT,
    created_at    TEXT NOT NULL,
    resolved      INTEGER NOT NULL DEFAULT 0
);

CREATE TABLE IF NOT EXISTS checklist (
    client_id  TEXT NOT NULL,
    item_id    TEXT NOT NULL,
    done       INTEGER NOT NULL,
    PRIMARY KEY (client_id, item_id)
);
"""

SEED_ANNOUNCEMENTS = [
    ("Welcome First-Year Students!",
     "Welcome to the college! Explore the Campus Survival Guide to understand "
     "important locations, facilities, rules and useful information.",
     "2026-10-06"),
    ("Important College Notice",
     "Students are advised to regularly check the official college notice board "
     "for important academic updates, examination notices and events.",
     "2026-10-06"),
    ("Library Reminder",
     "Students should carry their library card while borrowing books and "
     "maintain silence inside the library.",
     "2026-10-06"),
]


def init_db():
    db = sqlite3.connect(DB_PATH)
    db.executescript(SCHEMA)
    if db.execute("SELECT COUNT(*) FROM announcements").fetchone()[0] == 0:
        db.executemany(
            "INSERT INTO announcements (title, body, posted_on) VALUES (?, ?, ?)",
            SEED_ANNOUNCEMENTS,
        )
    db.commit()
    db.close()


# --------------------------------------------------------------------------
# CORS + small security headers
# --------------------------------------------------------------------------
@app.after_request
def add_headers(resp):
    origin = request.headers.get("Origin")
    if origin in ALLOWED_ORIGINS:
        resp.headers["Access-Control-Allow-Origin"] = origin
        resp.headers["Vary"] = "Origin"
        resp.headers["Access-Control-Allow-Headers"] = "Content-Type, X-Client-Id, X-Admin-Token"
        resp.headers["Access-Control-Allow-Methods"] = "GET, POST, PUT, PATCH, DELETE, OPTIONS"
    resp.headers["X-Content-Type-Options"] = "nosniff"
    return resp


@app.route("/api/<path:_any>", methods=["OPTIONS"])
def preflight(_any):
    return ("", 204)


# --------------------------------------------------------------------------
# Error handling: always return JSON for /api/* so the frontend can show it
# --------------------------------------------------------------------------
def error(message, status=400, field=None):
    body = {"ok": False, "error": message}
    if field:
        body["field"] = field
    return jsonify(body), status


@app.errorhandler(RequestEntityTooLarge)
def too_large(_e):
    return error("Photo is too large. Maximum size is 5 MB.", 413, "photo")


@app.errorhandler(HTTPException)
def http_error(e):
    if request.path.startswith("/api/"):
        return error(e.description, e.code)
    return e


@app.errorhandler(Exception)
def unexpected(e):
    app.logger.exception(e)
    if request.path.startswith("/api/"):
        return error("Something went wrong on the server.", 500)
    raise e


# --------------------------------------------------------------------------
# Auth helper for admin-only routes
# --------------------------------------------------------------------------
def require_admin():
    token = request.headers.get("X-Admin-Token", "")
    if not secrets.compare_digest(token, ADMIN_TOKEN):
        return error("Admin token missing or invalid.", 401)
    return None


# --------------------------------------------------------------------------
# API: health
# --------------------------------------------------------------------------
@app.get("/api/health")
def health():
    return jsonify(ok=True, time=datetime.now(CAMPUS_TZ).isoformat(timespec="seconds"))


# --------------------------------------------------------------------------
# API: announcements
# --------------------------------------------------------------------------
@app.get("/api/announcements")
def list_announcements():
    rows = get_db().execute(
        "SELECT id, title, body, posted_on FROM announcements "
        "ORDER BY posted_on DESC, id DESC"
    ).fetchall()
    return jsonify(ok=True, announcements=[dict(r) for r in rows])


@app.post("/api/announcements")
def create_announcement():
    denied = require_admin()
    if denied:
        return denied
    data = request.get_json(silent=True) or {}
    title = str(data.get("title", "")).strip()
    body = str(data.get("body", "")).strip()
    if not title or not body:
        return error("Both 'title' and 'body' are required.")
    if len(title) > 150 or len(body) > 2000:
        return error("Title (max 150) or body (max 2000) is too long.")
    posted_on = datetime.now(CAMPUS_TZ).date().isoformat()
    db = get_db()
    cur = db.execute(
        "INSERT INTO announcements (title, body, posted_on) VALUES (?, ?, ?)",
        (title, body, posted_on),
    )
    db.commit()
    return jsonify(ok=True, id=cur.lastrowid), 201


@app.delete("/api/announcements/<int:ann_id>")
def delete_announcement(ann_id):
    denied = require_admin()
    if denied:
        return denied
    db = get_db()
    cur = db.execute("DELETE FROM announcements WHERE id = ?", (ann_id,))
    db.commit()
    if cur.rowcount == 0:
        return error("Announcement not found.", 404)
    return jsonify(ok=True)


# --------------------------------------------------------------------------
# API: open / closed status (server decides, using campus time zone)
# --------------------------------------------------------------------------
@app.get("/api/status")
def status():
    now = datetime.now(CAMPUS_TZ)
    minutes = now.hour * 60 + now.minute
    result = {}
    for element_id, (label, (oh, om, ch, cm)) in OFFICE_HOURS.items():
        result[element_id] = {
            "label": label,
            "open": (oh * 60 + om) <= minutes < (ch * 60 + cm),
        }
    return jsonify(ok=True, status=result, server_time=now.isoformat(timespec="seconds"))


# --------------------------------------------------------------------------
# API: lost & found
# --------------------------------------------------------------------------
_recent_posts = {}          # ip -> [timestamps]; tiny in-memory rate limiter
RATE_LIMIT, RATE_WINDOW = 5, 600   # 5 submissions / 10 minutes / IP


def rate_limited(ip):
    now = time.time()
    hits = [t for t in _recent_posts.get(ip, []) if now - t < RATE_WINDOW]
    if len(hits) >= RATE_LIMIT:
        _recent_posts[ip] = hits
        return True
    hits.append(now)
    _recent_posts[ip] = hits
    return False


def save_photo(file_storage):
    """Validate and store an uploaded image. Returns the stored filename or None."""
    if not file_storage or not file_storage.filename:
        return None
    ext = Path(file_storage.filename).suffix.lower()
    check = IMAGE_SIGNATURES.get(ext)
    if check is None:
        raise ValueError("Photo must be a JPG, PNG, GIF or WEBP image.")
    header = file_storage.stream.read(16)
    file_storage.stream.seek(0)
    if not check(header):
        raise ValueError("That file does not look like a valid image.")
    name = f"{secrets.token_hex(16)}{ext}"      # never trust the client filename
    file_storage.save(UPLOAD_DIR / name)
    return name


@app.post("/api/lost-found")
def submit_lost_found():
    if rate_limited(request.remote_addr or "unknown"):
        return error("Too many submissions. Please try again in a few minutes.", 429)

    form = request.form
    student_name = form.get("studentName", "").strip()
    student_class = form.get("studentClass", "").strip()
    item_name = form.get("foundItem", "").strip()
    description = form.get("description", "").strip()
    phone = form.get("phone", "").strip()

    if not student_name or len(student_name) > 100:
        return error("Please enter your name (max 100 characters).", field="studentName")
    if not student_class or len(student_class) > 50:
        return error("Please enter your class (max 50 characters).", field="studentClass")
    if not item_name or len(item_name) > 100:
        return error("Please enter the item name (max 100 characters).", field="foundItem")
    if not description or len(description) > 1000:
        return error("Please describe the item (max 1000 characters).", field="description")
    if not (phone.isdigit() and len(phone) == 10):
        return error("Contact number must be exactly 10 digits.", field="phone")

    try:
        photo_file = save_photo(request.files.get("photo"))
    except ValueError as exc:
        return error(str(exc), field="photo")

    db = get_db()
    cur = db.execute(
        "INSERT INTO lost_found "
        "(student_name, student_class, item_name, description, phone, photo_file, created_at) "
        "VALUES (?, ?, ?, ?, ?, ?, ?)",
        (student_name, student_class, item_name, description, phone, photo_file,
         datetime.now(CAMPUS_TZ).isoformat(timespec="seconds")),
    )
    db.commit()
    return jsonify(
        ok=True,
        id=cur.lastrowid,
        message=(f"Thank you, {student_name}. Your Lost and Found form for "
                 f"'{item_name}' has been submitted successfully. Class: {student_class}."),
    ), 201


@app.get("/api/lost-found")
def list_lost_found():
    """Admin only - submissions contain phone numbers, so they are not public."""
    denied = require_admin()
    if denied:
        return denied
    rows = get_db().execute(
        "SELECT * FROM lost_found ORDER BY id DESC"
    ).fetchall()
    items = []
    for r in rows:
        d = dict(r)
        d["photo_url"] = f"/uploads/{d['photo_file']}" if d["photo_file"] else None
        items.append(d)
    return jsonify(ok=True, items=items)


@app.patch("/api/lost-found/<int:item_id>")
def resolve_lost_found(item_id):
    denied = require_admin()
    if denied:
        return denied
    resolved = 1 if (request.get_json(silent=True) or {}).get("resolved", True) else 0
    db = get_db()
    cur = db.execute("UPDATE lost_found SET resolved = ? WHERE id = ?", (resolved, item_id))
    db.commit()
    if cur.rowcount == 0:
        return error("Item not found.", 404)
    return jsonify(ok=True)


@app.get("/uploads/<path:filename>")
def uploaded_file(filename):
    return send_from_directory(UPLOAD_DIR, filename)


# --------------------------------------------------------------------------
# API: checklist progress (anonymous - tied to a random id kept in the browser)
# --------------------------------------------------------------------------
def client_id_or_error():
    cid = request.headers.get("X-Client-Id", "").strip()
    if not (8 <= len(cid) <= 64) or not all(c.isalnum() or c in "-_" for c in cid):
        return None, error("Missing or invalid X-Client-Id header.", 400)
    return cid, None


@app.get("/api/checklist")
def get_checklist():
    cid, err = client_id_or_error()
    if err:
        return err
    rows = get_db().execute(
        "SELECT item_id, done FROM checklist WHERE client_id = ?", (cid,)
    ).fetchall()
    items = {item: False for item in CHECKLIST_ITEMS}
    items.update({r["item_id"]: bool(r["done"]) for r in rows if r["item_id"] in CHECKLIST_ITEMS})
    return jsonify(ok=True, items=items)


@app.put("/api/checklist")
def save_checklist():
    """Body: {"items": {"idcard": true, "bus": false, ...}}"""
    cid, err = client_id_or_error()
    if err:
        return err
    items = (request.get_json(silent=True) or {}).get("items")
    if not isinstance(items, dict):
        return error("Body must be JSON like {\"items\": {\"idcard\": true}}.")
    unknown = set(items) - CHECKLIST_ITEMS
    if unknown:
        return error(f"Unknown checklist item(s): {', '.join(sorted(unknown))}.")
    db = get_db()
    db.executemany(
        "INSERT INTO checklist (client_id, item_id, done) VALUES (?, ?, ?) "
        "ON CONFLICT(client_id, item_id) DO UPDATE SET done = excluded.done",
        [(cid, k, 1 if v else 0) for k, v in items.items()],
    )
    db.commit()
    return jsonify(ok=True)


@app.delete("/api/checklist")
def reset_checklist():
    cid, err = client_id_or_error()
    if err:
        return err
    db = get_db()
    db.execute("DELETE FROM checklist WHERE client_id = ?", (cid,))
    db.commit()
    return jsonify(ok=True)


# --------------------------------------------------------------------------
# Serve the frontend (same origin as the API => no CORS needed)
# --------------------------------------------------------------------------
@app.get("/")
def index():
    return send_from_directory(FRONTEND_DIR, "index.html")


@app.get("/<path:filename>")
def frontend_files(filename):
    if filename.startswith("api/"):
        return error("Unknown API endpoint.", 404)
    return send_from_directory(FRONTEND_DIR, filename)


init_db()

if __name__ == "__main__":
    app.run(host="127.0.0.1", port=5000, debug=True)
