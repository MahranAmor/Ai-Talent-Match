"""Accounts and roles: candidate, recruiter, admin.

Passwords are hashed with scrypt (standard library) and a random salt, never stored in clear. The
session is a signed HttpOnly cookie (Starlette SessionMiddleware) holding only the user id; the
signing key is created once in data/app/secret.key. Each endpoint declares the roles it accepts with
`Depends(require("recruiter", "admin"))`. An admin account is created from the command line only:

  python -m service.auth create-admin you@example.org "Your Name"      (from src/, asks the password)
"""
from __future__ import annotations

import base64
import hashlib
import hmac
import os
import re
import secrets
import threading
import time

from fastapi import APIRouter, Depends, HTTPException, Request
from pydantic import BaseModel, Field

from . import store

ROLES = ("candidate", "recruiter", "admin")
SELF_SERVICE = ("candidate", "recruiter")
N, R, P = 2 ** 14, 8, 1
EMAIL = re.compile(r"^[^@\s]+@[^@\s]+\.[^@\s]+$")
router = APIRouter(prefix="/api/auth")
_fails: dict[str, list[float]] = {}
_fails_lock = threading.Lock()


def secret_key() -> str:
    f = store.APP / "secret.key"
    if not f.exists():
        store.APP.mkdir(parents=True, exist_ok=True)
        f.write_text(secrets.token_urlsafe(48), encoding="utf-8")
    return f.read_text(encoding="utf-8").strip()


def hash_password(pw: str) -> str:
    salt = os.urandom(16)
    h = hashlib.scrypt(pw.encode(), salt=salt, n=N, r=R, p=P, dklen=32)
    return f"scrypt${N}${R}${P}${base64.b64encode(salt).decode()}${base64.b64encode(h).decode()}"


def check_password(pw: str, stored: str) -> bool:
    try:
        _, n, r, p, salt, h = stored.split("$")
        got = hashlib.scrypt(pw.encode(), salt=base64.b64decode(salt), n=int(n), r=int(r), p=int(p), dklen=32)
        return hmac.compare_digest(got, base64.b64decode(h))
    except Exception:  # noqa: BLE001 - a malformed hash never authenticates
        return False


def public(u: dict) -> dict:
    return {"id": u["id"], "email": u["email"], "name": u["name"], "role": u["role"]}


def create_user(email: str, name: str, password: str, role: str) -> dict:
    email = email.strip().lower()
    if role not in ROLES:
        raise HTTPException(400, "rôle inconnu")
    if not EMAIL.match(email):
        raise HTTPException(400, "adresse e-mail invalide")
    if len(password) < 8:
        raise HTTPException(400, "mot de passe trop court (8 caractères au moins)")
    if store.one("SELECT id FROM users WHERE email = ?", email):
        raise HTTPException(409, "un compte existe déjà avec cette adresse")
    u = {"id": store.new_id(), "email": email, "name": name.strip()[:80] or email.split("@")[0], "role": role,
         "pw_hash": hash_password(password), "created": store.now()}
    store.run("INSERT INTO users (id, email, name, role, pw_hash, created) VALUES (?, ?, ?, ?, ?, ?)",
              *u.values())
    return u


# ---------------------------------------------------------------- dependencies

def current_user(request: Request) -> dict:
    uid = request.session.get("uid")
    u = store.one("SELECT * FROM users WHERE id = ?", uid) if uid else None
    if not u:
        raise HTTPException(401, "connexion requise")
    return u


def require(*roles: str):
    def dep(u: dict = Depends(current_user)) -> dict:
        if u["role"] not in roles:
            raise HTTPException(403, "accès réservé : " + ", ".join(roles))
        return u
    return dep


# ---------------------------------------------------------------- endpoints

class RegisterIn(BaseModel):
    email: str = Field(max_length=200)
    name: str = Field("", max_length=80)
    password: str = Field(min_length=8, max_length=200)
    role: str = "candidate"


class LoginIn(BaseModel):
    email: str = Field(max_length=200)
    password: str = Field(max_length=200)


@router.post("/register")
def register(b: RegisterIn, request: Request):
    if b.role not in SELF_SERVICE:
        raise HTTPException(403, "ce rôle ne s'obtient pas par inscription")
    u = create_user(b.email, b.name, b.password, b.role)
    request.session.clear()
    request.session["uid"] = u["id"]
    return public(u)


def _too_many(email: str) -> bool:
    """5 failed logins for an address within 10 minutes lock it for the rest of that window."""
    with _fails_lock:
        t = time.time()
        _fails[email] = [x for x in _fails.get(email, []) if t - x < 600]
        return len(_fails[email]) >= 5


@router.post("/login")
def login(b: LoginIn, request: Request):
    email = b.email.strip().lower()
    if _too_many(email):
        raise HTTPException(429, "trop d'essais : réessayez dans 10 minutes")
    u = store.one("SELECT * FROM users WHERE email = ?", email)
    if not u or not check_password(b.password, u["pw_hash"]):
        with _fails_lock:
            _fails.setdefault(email, []).append(time.time())
        raise HTTPException(401, "adresse ou mot de passe incorrect")
    with _fails_lock:
        _fails.pop(email, None)
    request.session.clear()
    request.session["uid"] = u["id"]
    return public(u)


@router.post("/logout")
def logout(request: Request):
    request.session.clear()
    return {"ok": True}


@router.get("/me")
def me(u: dict = Depends(current_user)):
    return public(u)


# ---------------------------------------------------------------- demo accounts (presentation only)

DEMO = {"candidate": ("demo-candidat@talentmatch.local", "Candidat·e de démonstration"),
        "recruiter": ("demo-recruteur@talentmatch.local", "Recruteur·se de démonstration")}


def demo_enabled() -> bool:
    """One-click demo accounts, for a presentation: off unless TALENTMATCH_DEMO=1, since anyone who reaches the
    app could then use it without a password."""
    return os.environ.get("TALENTMATCH_DEMO") == "1"


@router.get("/config")
def config():
    return {"demo": demo_enabled()}


class DemoIn(BaseModel):
    role: str


@router.post("/demo")
def demo_login(b: DemoIn, request: Request):
    if not demo_enabled():
        raise HTTPException(404, "comptes de démonstration désactivés (TALENTMATCH_DEMO=1 pour les activer)")
    if b.role not in DEMO:
        raise HTTPException(400, "rôle inconnu")
    email, name = DEMO[b.role]
    u = store.one("SELECT * FROM users WHERE email = ?", email)
    if not u:                          # a random password nobody knows: the account opens only from this button
        u = create_user(email, name, secrets.token_urlsafe(24), b.role)
    request.session.clear()
    request.session["uid"] = u["id"]
    return public(u)


def _cli() -> None:
    import getpass
    import sys
    if len(sys.argv) < 4 or sys.argv[1] != "create-admin":
        sys.exit('usage: python -m service.auth create-admin EMAIL "NAME"')
    store.init()
    pw = getpass.getpass("Mot de passe (8 caractères au moins) : ")
    u = create_user(sys.argv[2], sys.argv[3], pw, "admin")
    print("admin créé :", u["email"])


if __name__ == "__main__":
    _cli()
