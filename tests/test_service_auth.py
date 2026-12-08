"""Accounts, roles and personal-data deletion (service/auth.py, service/store.py), on a throwaway database."""
import os
from datetime import datetime, timedelta

import pytest
from fastapi import Depends, FastAPI
from fastapi.testclient import TestClient
from starlette.middleware.sessions import SessionMiddleware

from service import auth, store


@pytest.fixture()
def db(tmp_path, monkeypatch):
    monkeypatch.setattr(store, "APP", tmp_path)
    monkeypatch.setattr(store, "DB", tmp_path / "t.db")
    monkeypatch.setattr(store, "CVS", tmp_path / "cvs")
    auth._fails.clear()
    store.init()
    return tmp_path


@pytest.fixture()
def client(db):
    app = FastAPI(telemetry={"tracing": False, "metrics": False, "logs": False, "auto_configure": False})
    app.add_middleware(SessionMiddleware, secret_key="test", session_cookie="tm_session")
    app.include_router(auth.router)

    @app.get("/recruiter-only")
    def r(u: dict = Depends(auth.require("recruiter", "admin"))):
        return {"ok": u["email"]}
    return TestClient(app)


def test_password_hash_roundtrip():
    h = auth.hash_password("correct horse")
    assert h.startswith("scrypt$") and "correct horse" not in h
    assert auth.check_password("correct horse", h)
    assert not auth.check_password("wrong", h)
    assert not auth.check_password("x", "garbage")
    assert auth.hash_password("same") != auth.hash_password("same")     # random salt


def test_register_login_me_logout(client):
    r = client.post("/api/auth/register", json={"email": "A@x.org", "name": "A", "password": "longenough", "role": "candidate"})
    assert r.status_code == 200 and r.json()["email"] == "a@x.org"
    assert client.get("/api/auth/me").json()["role"] == "candidate"
    client.post("/api/auth/logout")
    assert client.get("/api/auth/me").status_code == 401
    assert client.post("/api/auth/login", json={"email": "a@x.org", "password": "nope"}).status_code == 401
    assert client.post("/api/auth/login", json={"email": "a@x.org", "password": "longenough"}).status_code == 200


def test_admin_not_self_service_and_duplicates(client):
    assert client.post("/api/auth/register", json={"email": "b@x.org", "password": "longenough", "role": "admin"}).status_code == 403
    assert client.post("/api/auth/register", json={"email": "b@x.org", "password": "short", "role": "candidate"}).status_code == 422
    assert client.post("/api/auth/register", json={"email": "b@x.org", "password": "longenough"}).status_code == 200
    assert client.post("/api/auth/register", json={"email": "B@x.org", "password": "longenough"}).status_code == 409


def test_role_guard(client):
    client.post("/api/auth/register", json={"email": "c@x.org", "password": "longenough", "role": "candidate"})
    assert client.get("/recruiter-only").status_code == 403
    client.post("/api/auth/logout")
    assert client.get("/recruiter-only").status_code == 401
    client.post("/api/auth/register", json={"email": "r@x.org", "password": "longenough", "role": "recruiter"})
    assert client.get("/recruiter-only").status_code == 200


def test_lockout_after_five_failures(client):
    client.post("/api/auth/register", json={"email": "d@x.org", "password": "longenough"})
    for _ in range(5):
        assert client.post("/api/auth/login", json={"email": "d@x.org", "password": "bad"}).status_code == 401
    assert client.post("/api/auth/login", json={"email": "d@x.org", "password": "longenough"}).status_code == 429


def test_demo_login_off_by_default(client, monkeypatch):
    monkeypatch.delenv("TALENTMATCH_DEMO", raising=False)
    assert client.get("/api/auth/config").json() == {"demo": False}
    assert client.post("/api/auth/demo", json={"role": "recruiter"}).status_code == 404
    monkeypatch.setenv("TALENTMATCH_DEMO", "1")
    assert client.post("/api/auth/demo", json={"role": "admin"}).status_code == 400
    assert client.post("/api/auth/demo", json={"role": "recruiter"}).json()["role"] == "recruiter"
    assert client.get("/recruiter-only").status_code == 200


def _seed(user_id: str, cv_path, uploaded: str):
    cid, pid = store.new_id(), store.new_id()
    cv_path.parent.mkdir(parents=True, exist_ok=True)
    cv_path.write_bytes(b"%PDF")
    store.run("INSERT INTO cvs VALUES (?, ?, ?, ?, ?, ?, ?)", cid, user_id, "cv.pdf", str(cv_path), "0" * 64, uploaded, uploaded)
    store.run("INSERT INTO profiles (id, owner, cv, source, student, lang, profile, pipeline, created) "
              "VALUES (?, ?, ?, 'upload', 0, 'fr', '{}', 'p', ?)", pid, user_id, cid, uploaded)
    store.run("INSERT INTO applications VALUES (?, ?, ?, 'li-1', '{}', 'sent', ?, ?)", store.new_id(), user_id, pid, uploaded, uploaded)
    return cid


def test_delete_user_data_keeps_others(db):
    a = auth.create_user("a@x.org", "A", "longenough", "candidate")
    b = auth.create_user("b@x.org", "B", "longenough", "candidate")
    _seed(a["id"], db / "cvs" / "a.pdf", store.now())
    _seed(b["id"], db / "cvs" / "b.pdf", store.now())
    n = store.delete_user_data(a["id"])
    assert n["cvs"] == 1 and n["applications"] == 1
    assert not (db / "cvs" / "a.pdf").exists() and (db / "cvs" / "b.pdf").exists()
    assert store.one("SELECT COUNT(*) AS n FROM profiles")["n"] == 1
    assert store.one("SELECT id FROM users WHERE id = ?", a["id"])            # account kept
    store.delete_user_data(a["id"], account=True)
    assert store.one("SELECT id FROM users WHERE id = ?", a["id"]) is None


def test_purge_expired(db):
    a = auth.create_user("a@x.org", "A", "longenough", "candidate")
    old = (datetime.now() - timedelta(days=store.RETENTION_DAYS + 1)).isoformat(timespec="seconds")
    _seed(a["id"], db / "cvs" / "old.pdf", old)
    _seed(a["id"], db / "cvs" / "new.pdf", store.now())
    assert store.purge_expired() == 1
    assert not (db / "cvs" / "old.pdf").exists() and (db / "cvs" / "new.pdf").exists()
    assert store.one("SELECT COUNT(*) AS n FROM applications")["n"] == 1
    assert store.one("SELECT COUNT(*) AS n FROM profiles")["n"] == 1
