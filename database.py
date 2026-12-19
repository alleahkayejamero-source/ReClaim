"""SQLite connection helpers, schema and reference data for ReClaim."""
import sqlite3
from datetime import datetime, timedelta, timezone

from flask import current_app, g

from config import CAMPUS_LOCATIONS, CATEGORIES, DEFAULT_SETTINGS, SENSITIVE_CATEGORIES

PH_TZ = timezone(timedelta(hours=8))   # Philippine Standard Time (no daylight saving)


def now_ph() -> datetime:
    return datetime.now(PH_TZ).replace(tzinfo=None)


def now_str() -> str:
    return now_ph().strftime("%Y-%m-%d %H:%M:%S")


SCHEMA = """
CREATE TABLE IF NOT EXISTS users (
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  id_number TEXT,
  full_name TEXT NOT NULL,
  email TEXT NOT NULL UNIQUE,
  password_hash TEXT NOT NULL,
  role TEXT NOT NULL DEFAULT 'user' CHECK (role IN ('user','admin','sysadmin')),
  user_type TEXT NOT NULL DEFAULT 'student' CHECK (user_type IN ('student','faculty','staff')),
  department TEXT,
  phone TEXT,
  is_active INTEGER NOT NULL DEFAULT 1,
  failed_logins INTEGER NOT NULL DEFAULT 0,
  locked_until TEXT,
  created_at TEXT NOT NULL,
  last_login TEXT
);

CREATE TABLE IF NOT EXISTS item_categories (
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  name TEXT NOT NULL UNIQUE,
  sensitive INTEGER NOT NULL DEFAULT 0
);

CREATE TABLE IF NOT EXISTS campus_locations (
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  name TEXT NOT NULL UNIQUE,
  zone TEXT NOT NULL,
  x REAL NOT NULL,
  y REAL NOT NULL,
  w REAL NOT NULL DEFAULT 10,
  h REAL NOT NULL DEFAULT 8
);

CREATE TABLE IF NOT EXISTS settings (
  key TEXT PRIMARY KEY,
  value TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS lost_items (
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  report_id TEXT NOT NULL UNIQUE,
  user_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
  item_name TEXT NOT NULL,
  category TEXT NOT NULL REFERENCES item_categories(name),
  color TEXT,
  brand TEXT,
  distinguishing TEXT,
  description TEXT,
  location TEXT NOT NULL,
  lost_at TEXT NOT NULL,
  additional_details TEXT,
  contact_info TEXT,
  image_path TEXT,
  image_features TEXT,
  status TEXT NOT NULL DEFAULT 'Report Submitted',
  review_state TEXT NOT NULL DEFAULT 'pending' CHECK (review_state IN ('pending','approved','rejected')),
  review_note TEXT,
  reviewed_by INTEGER REFERENCES users(id),
  reviewed_at TEXT,
  flag TEXT NOT NULL DEFAULT 'none' CHECK (flag IN ('none','suspicious','duplicate')),
  created_at TEXT NOT NULL,
  updated_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS found_items (
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  report_id TEXT NOT NULL UNIQUE,
  user_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
  item_name TEXT NOT NULL,
  category TEXT NOT NULL REFERENCES item_categories(name),
  color TEXT,
  brand TEXT,
  description TEXT,
  location TEXT NOT NULL,
  found_at TEXT NOT NULL,
  storage_location TEXT NOT NULL,
  additional_observations TEXT,
  private_details TEXT,
  is_anonymous INTEGER NOT NULL DEFAULT 0,
  contact_info TEXT,
  image_path TEXT,
  image_features TEXT,
  status TEXT NOT NULL DEFAULT 'Report Submitted',
  review_state TEXT NOT NULL DEFAULT 'pending' CHECK (review_state IN ('pending','approved','rejected')),
  review_note TEXT,
  reviewed_by INTEGER REFERENCES users(id),
  reviewed_at TEXT,
  flag TEXT NOT NULL DEFAULT 'none' CHECK (flag IN ('none','suspicious','duplicate')),
  disposition TEXT NOT NULL DEFAULT 'Held at Lost and Found',
  created_at TEXT NOT NULL,
  updated_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS item_matches (
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  lost_id INTEGER NOT NULL REFERENCES lost_items(id) ON DELETE CASCADE,
  found_id INTEGER NOT NULL REFERENCES found_items(id) ON DELETE CASCADE,
  score REAL NOT NULL,
  tier TEXT NOT NULL,
  breakdown TEXT NOT NULL,
  reasons TEXT NOT NULL,
  conflicts TEXT NOT NULL,
  admin_status TEXT NOT NULL DEFAULT 'pending' CHECK (admin_status IN ('pending','confirmed','dismissed')),
  notified INTEGER NOT NULL DEFAULT 0,
  created_at TEXT NOT NULL,
  updated_at TEXT NOT NULL,
  UNIQUE (lost_id, found_id)
);

CREATE TABLE IF NOT EXISTS claim_requests (
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  claim_code TEXT NOT NULL UNIQUE,
  match_id INTEGER NOT NULL REFERENCES item_matches(id) ON DELETE CASCADE,
  lost_id INTEGER NOT NULL REFERENCES lost_items(id) ON DELETE CASCADE,
  found_id INTEGER NOT NULL REFERENCES found_items(id) ON DELETE CASCADE,
  claimant_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
  status TEXT NOT NULL DEFAULT 'Claim Submitted',
  proof_path TEXT,
  sensitive INTEGER NOT NULL DEFAULT 0,
  additional_review_done INTEGER NOT NULL DEFAULT 0,
  admin_id INTEGER REFERENCES users(id),
  admin_note TEXT,
  created_at TEXT NOT NULL,
  decided_at TEXT
);

CREATE TABLE IF NOT EXISTS verification_records (
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  claim_id INTEGER NOT NULL REFERENCES claim_requests(id) ON DELETE CASCADE,
  question TEXT NOT NULL,
  answer TEXT NOT NULL,
  created_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS recovery_records (
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  claim_id INTEGER NOT NULL UNIQUE REFERENCES claim_requests(id) ON DELETE CASCADE,
  lost_id INTEGER NOT NULL REFERENCES lost_items(id),
  found_id INTEGER NOT NULL REFERENCES found_items(id),
  collection_location TEXT,
  collection_date TEXT,
  receiving_person TEXT,
  releasing_personnel TEXT,
  notes TEXT,
  final_status TEXT NOT NULL DEFAULT 'Ready for Collection',
  created_by INTEGER REFERENCES users(id),
  created_at TEXT NOT NULL,
  returned_at TEXT
);

CREATE TABLE IF NOT EXISTS notifications (
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  user_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
  title TEXT NOT NULL,
  message TEXT NOT NULL,
  link TEXT,
  kind TEXT NOT NULL DEFAULT 'info',
  is_read INTEGER NOT NULL DEFAULT 0,
  created_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS activity_logs (
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  user_id INTEGER REFERENCES users(id) ON DELETE SET NULL,
  action TEXT NOT NULL,
  details TEXT,
  ip_address TEXT,
  created_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS status_history (
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  item_type TEXT NOT NULL CHECK (item_type IN ('lost','found')),
  item_id INTEGER NOT NULL,
  status TEXT NOT NULL,
  note TEXT,
  actor_id INTEGER REFERENCES users(id) ON DELETE SET NULL,
  created_at TEXT NOT NULL
);

CREATE INDEX IF NOT EXISTS idx_lost_user ON lost_items(user_id);
CREATE INDEX IF NOT EXISTS idx_lost_status ON lost_items(status, review_state);
CREATE INDEX IF NOT EXISTS idx_lost_category ON lost_items(category);
CREATE INDEX IF NOT EXISTS idx_lost_created ON lost_items(created_at);
CREATE INDEX IF NOT EXISTS idx_found_user ON found_items(user_id);
CREATE INDEX IF NOT EXISTS idx_found_status ON found_items(status, review_state);
CREATE INDEX IF NOT EXISTS idx_found_category ON found_items(category);
CREATE INDEX IF NOT EXISTS idx_found_created ON found_items(created_at);
CREATE INDEX IF NOT EXISTS idx_match_score ON item_matches(score);
CREATE INDEX IF NOT EXISTS idx_match_lost ON item_matches(lost_id);
CREATE INDEX IF NOT EXISTS idx_match_found ON item_matches(found_id);
CREATE INDEX IF NOT EXISTS idx_claim_status ON claim_requests(status);
CREATE INDEX IF NOT EXISTS idx_claim_claimant ON claim_requests(claimant_id);
CREATE INDEX IF NOT EXISTS idx_notif_user ON notifications(user_id, is_read);
CREATE INDEX IF NOT EXISTS idx_log_created ON activity_logs(created_at);
CREATE INDEX IF NOT EXISTS idx_hist_item ON status_history(item_type, item_id);
"""


def get_db() -> sqlite3.Connection:
    if "db" not in g:
        g.db = sqlite3.connect(current_app.config["DATABASE"])
        g.db.row_factory = sqlite3.Row
        g.db.execute("PRAGMA foreign_keys = ON")
    return g.db


def close_db(_exc=None):
    db = g.pop("db", None)
    if db is not None:
        db.close()


def query_all(sql, args=()):
    return get_db().execute(sql, args).fetchall()


def query_one(sql, args=()):
    return get_db().execute(sql, args).fetchone()


def execute(sql, args=()):
    db = get_db()
    cur = db.execute(sql, args)
    db.commit()
    return cur.lastrowid


def init_db():
    """Create tables and reference data (safe to run repeatedly)."""
    db = get_db()
    db.executescript(SCHEMA)
    for name in CATEGORIES:
        db.execute("INSERT OR IGNORE INTO item_categories (name, sensitive) VALUES (?, ?)",
                   (name, 1 if name in SENSITIVE_CATEGORIES else 0))
    cols = {r["name"] for r in db.execute("PRAGMA table_info(campus_locations)")}
    for col in ("w", "h"):                      # upgrade databases created before the map update
        if col not in cols:
            db.execute(f"ALTER TABLE campus_locations ADD COLUMN {col} REAL NOT NULL DEFAULT 10")
    for name, zone, x, y, w, h in CAMPUS_LOCATIONS:
        db.execute("""INSERT INTO campus_locations (name, zone, x, y, w, h) VALUES (?,?,?,?,?,?)
                      ON CONFLICT(name) DO UPDATE SET zone=excluded.zone, x=excluded.x, y=excluded.y,
                      w=excluded.w, h=excluded.h""", (name, zone, x, y, w, h))
    marks = ",".join("?" for _ in CAMPUS_LOCATIONS)
    db.execute(f"DELETE FROM campus_locations WHERE name NOT IN ({marks})", [l[0] for l in CAMPUS_LOCATIONS])
    for key, value in DEFAULT_SETTINGS.items():
        db.execute("INSERT OR IGNORE INTO settings (key, value) VALUES (?, ?)", (key, str(value)))
    db.commit()


def get_settings() -> dict:
    """Return all settings as floats (falls back to defaults)."""
    out = dict(DEFAULT_SETTINGS)
    for row in query_all("SELECT key, value FROM settings"):
        try:
            out[row["key"]] = float(row["value"])
        except ValueError:
            pass
    return out


def get_locations() -> dict:
    return {r["name"]: (r["x"], r["y"]) for r in query_all("SELECT name, x, y FROM campus_locations")}
