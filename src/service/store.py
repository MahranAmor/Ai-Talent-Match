"""The app's persistent state: one SQLite file, data/app/talentmatch.db (data/ is not in git).

Users, uploaded CVs, A1 profiles, recruiter offers, applications and cached rankings. CVs are
personal data: each upload stores the consent date, every row of a user can be deleted at once
(`delete_user_data`), and `purge_expired` removes CVs, profiles and applications older than
RETENTION_DAYS. CV files are kept in data/app/cvs/, outside the folder the web server serves.
The frozen evaluation data (corpus, demo applicants, gold labels) stays in files, never here.
"""
from __future__ import annotations

import json
import sqlite3
import threading
import uuid
from contextlib import contextmanager
from datetime import datetime, timedelta
from pathlib import Path

from .engine import DATA

APP = DATA / "app"
DB = APP / "talentmatch.db"
CVS = APP / "cvs"
RETENTION_DAYS = 180
LIVE_DAYS = 60          # imported external offers (service.sources) are stale after two months
_lock = threading.RLock()

SCHEMA = """
CREATE TABLE IF NOT EXISTS users (
  id TEXT PRIMARY KEY, email TEXT UNIQUE NOT NULL, name TEXT NOT NULL,
  role TEXT NOT NULL CHECK (role IN ('candidate', 'recruiter', 'admin')),
  pw_hash TEXT NOT NULL, created TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS cvs (
  id TEXT PRIMARY KEY, owner TEXT NOT NULL REFERENCES users(id) ON DELETE CASCADE,
  filename TEXT NOT NULL, path TEXT NOT NULL, sha256 TEXT NOT NULL, uploaded TEXT NOT NULL, consent TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS profiles (
  id TEXT PRIMARY KEY, owner TEXT NOT NULL REFERENCES users(id) ON DELETE CASCADE,
  cv TEXT REFERENCES cvs(id) ON DELETE CASCADE, source TEXT NOT NULL, qid TEXT,
  student INTEGER NOT NULL, lang TEXT NOT NULL, profile TEXT NOT NULL, masked TEXT,
  pipeline TEXT NOT NULL, created TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS offers (
  id TEXT PRIMARY KEY, owner TEXT NOT NULL REFERENCES users(id) ON DELETE CASCADE,
  title TEXT NOT NULL, company TEXT NOT NULL, offer TEXT NOT NULL, brief TEXT,
  published INTEGER NOT NULL DEFAULT 0, created TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS applications (
  id TEXT PRIMARY KEY, candidate TEXT NOT NULL REFERENCES users(id) ON DELETE CASCADE,
  profile TEXT NOT NULL REFERENCES profiles(id) ON DELETE CASCADE, offer TEXT NOT NULL,
  letter TEXT NOT NULL, status TEXT NOT NULL CHECK (status IN ('draft', 'sent')),
  created TEXT NOT NULL, sent TEXT);
CREATE TABLE IF NOT EXISTS rankings (
  key TEXT PRIMARY KEY, offer TEXT NOT NULL, ranking TEXT NOT NULL, computed TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS live_offers (
  id TEXT PRIMARY KEY, source TEXT NOT NULL, offer TEXT NOT NULL, imported TEXT NOT NULL, dense TEXT);
CREATE TABLE IF NOT EXISTS settings (key TEXT PRIMARY KEY, value TEXT NOT NULL);
CREATE INDEX IF NOT EXISTS app_offer ON applications(offer, status);
"""


def setting(key: str, default=None):
    r = one("SELECT value FROM settings WHERE key = ?", key)
    return json.loads(r["value"]) if r else default


def set_setting(key: str, value) -> None:
    run("INSERT OR REPLACE INTO settings (key, value) VALUES (?, ?)", key, json.dumps(value, ensure_ascii=False))


def now() -> str:
    return datetime.now().isoformat(timespec="seconds")


def new_id() -> str:
    return uuid.uuid4().hex[:16]


@contextmanager
def db():
    with _lock:
        APP.mkdir(parents=True, exist_ok=True)
        con = sqlite3.connect(DB)
        con.row_factory = sqlite3.Row
        con.execute("PRAGMA foreign_keys = ON")
        try:
            yield con
            con.commit()
        finally:
            con.close()


def init() -> None:
    with db() as con:
        con.executescript(SCHEMA)


def one(sql: str, *args) -> dict | None:
    with db() as con:
        r = con.execute(sql, args).fetchone()
        return dict(r) if r else None


def rows(sql: str, *args) -> list[dict]:
    with db() as con:
        return [dict(r) for r in con.execute(sql, args).fetchall()]


def run(sql: str, *args) -> None:
    with db() as con:
        con.execute(sql, args)


# ---------------------------------------------------------------- personal data

def delete_user_data(user_id: str, account: bool = False) -> dict:
    """Every CV file and row of a user (profiles, applications, offers, cached rankings of their
    offers); with account=True, the account too."""
    with db() as con:
        files = [r["path"] for r in con.execute("SELECT path FROM cvs WHERE owner = ?", (user_id,))]
        offers = [r["id"] for r in con.execute("SELECT id FROM offers WHERE owner = ?", (user_id,))]
        n = {t: con.execute(f"SELECT COUNT(*) FROM {t} WHERE {c} = ?", (user_id,)).fetchone()[0]
             for t, c in (("cvs", "owner"), ("profiles", "owner"), ("applications", "candidate"), ("offers", "owner"))}
        con.execute("DELETE FROM applications WHERE candidate = ?", (user_id,))
        con.execute("DELETE FROM profiles WHERE owner = ?", (user_id,))
        con.execute("DELETE FROM cvs WHERE owner = ?", (user_id,))
        for o in offers:
            con.execute("DELETE FROM rankings WHERE offer = ?", (o,))
            con.execute("DELETE FROM applications WHERE offer = ?", (o,))
        con.execute("DELETE FROM offers WHERE owner = ?", (user_id,))
        con.execute("DELETE FROM rankings")          # rankings may list this user's applications
        if account:
            con.execute("DELETE FROM users WHERE id = ?", (user_id,))
    for f in files:
        Path(f).unlink(missing_ok=True)
    return n


def purge_expired(days: int = RETENTION_DAYS) -> int:
    """CVs (file and row), their profiles and applications older than the retention limit."""
    cut = (datetime.now() - timedelta(days=days)).isoformat(timespec="seconds")
    with db() as con:
        old = [dict(r) for r in con.execute("SELECT id, path FROM cvs WHERE uploaded < ?", (cut,))]
        con.execute("DELETE FROM applications WHERE created < ?", (cut,))
        con.execute("DELETE FROM profiles WHERE created < ? AND source = 'upload'", (cut,))
        for r in old:
            con.execute("DELETE FROM cvs WHERE id = ?", (r["id"],))
        if old:
            con.execute("DELETE FROM rankings")
        live_cut = (datetime.now() - timedelta(days=LIVE_DAYS)).isoformat(timespec="seconds")
        con.execute("DELETE FROM live_offers WHERE imported < ?", (live_cut,))
    for r in old:
        Path(r["path"]).unlink(missing_ok=True)
    return len(old)


def dumps(x) -> str:
    return json.dumps(x, ensure_ascii=False)
