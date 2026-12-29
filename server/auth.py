"""Server-side sessions and the access boundary for workspace routes."""

import secrets
import sqlite3
import time
from collections.abc import AsyncIterator
from hashlib import sha256
from typing import Annotated

import psycopg
from argon2.exceptions import VerificationError
from fastapi import Depends, FastAPI, HTTPException, Request, Response
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from pydantic import BaseModel, Field, SecretStr

from . import store
from .accounts import Accounts, Role, hasher
from .database import DATABASE_ERRORS, Database, connection
from .runtime import memory_slot

COOKIE = "resolveiq_session"
LIFETIME = 8 * 60 * 60
READ_QUERIES = {"/api/knowledge", "/api/cases/{case_id}/assistant"}


class User(BaseModel):
    username: str
    role: Role


class Login(BaseModel):
    username: str = Field(min_length=1, max_length=48)
    password: SecretStr = Field(min_length=1, max_length=256)


def digest(token: str) -> str:
    return sha256(token.encode()).hexdigest()


def current_user(request: Request) -> User | None:
    token = request.cookies.get(COOKIE)
    if not token:
        return None
    with connection(request.app.state.database) as db:
        row = db.execute(
            "SELECT username, account_stamp FROM sessions WHERE digest=? AND expires_at>?",
            (digest(token), int(time.time())),
        ).fetchone()
    if row:
        account = request.app.state.accounts.get(row["username"])
        if account and row["account_stamp"] == account.stamp:
            return User(username=row["username"], role=account.role)
    return None


async def authorize(
    request: Request, user: Annotated[User | None, Depends(current_user)]
) -> AsyncIterator[None]:
    if user is None:
        raise HTTPException(401, "Sign in to access the workspace.")
    route = request.scope["route"].path
    if user.role == "viewer" and request.method != "GET" and route not in READ_QUERIES:
        raise HTTPException(403, "This account has read-only access.")
    request.state.user = user
    token = store.actor.set(user.username)
    try:
        yield
    finally:
        store.actor.reset(token)


def require_manager(request: Request) -> None:
    if request.state.user.role != "manager":
        raise HTTPException(403, "This action requires a manager.")


def authenticate(
    path: Database, accounts: Accounts, login: Login, previous: str
) -> tuple[User, str]:
    username = login.username.strip().lower()
    account = accounts.get(username)
    now = int(time.time())
    # Bound the number of buckets even for arbitrary usernames. Count before the
    # expensive password check so simultaneous attempts share the same limit.
    bucket = username if account else "*"
    with connection(path) as db:
        count = db.execute(
            """INSERT INTO login_attempts VALUES (?, 1, ?)
               ON CONFLICT(bucket) DO UPDATE SET
                 attempts=CASE WHEN login_attempts.until_at<=? THEN 1 ELSE login_attempts.attempts+1 END,
                 until_at=CASE WHEN login_attempts.until_at<=? THEN excluded.until_at ELSE login_attempts.until_at END
               RETURNING attempts""",
            (bucket, now + 60, now, now),
        ).fetchone()["attempts"]
    if count > 5:
        raise HTTPException(
            429, "Too many attempts. Try again in a minute.", headers={"Retry-After": "60"}
        )
    # Perform the same Argon2id work for names outside the account list.
    check = account or next(iter(accounts.values()))
    try:
        with memory_slot():
            valid = hasher.verify(check.password_hash, login.password.get_secret_value())
    except VerificationError:
        valid = False
    if not account or not valid:
        raise HTTPException(401, "Incorrect username or password.")
    token = secrets.token_urlsafe(32)
    with connection(path) as db:
        db.execute("BEGIN")
        db.execute("DELETE FROM login_attempts WHERE bucket=?", (bucket,))
        db.execute("DELETE FROM sessions WHERE expires_at<=? OR digest=?", (now, digest(previous)))
        db.execute(
            "INSERT INTO sessions VALUES (?,?,?,?)",
            (digest(token), username, account.stamp, now + LIFETIME),
        )
    return User(username=username, role=account.role), token


def install(app: FastAPI, path: Database, *, local_http: bool) -> None:
    app.state.database = path

    @app.exception_handler(sqlite3.OperationalError)
    @app.exception_handler(psycopg.OperationalError)
    async def connection_interrupted(request: Request, exc: Exception):
        # A write may already have committed. Never replay it without confirmation.
        return JSONResponse(
            {
                "detail": "Database temporarily unavailable. Refresh and check the case before retrying."
            },
            status_code=503,
        )

    @app.middleware("http")
    async def guard_request(request: Request, call_next):
        if local_http and request.url.hostname not in {"127.0.0.1", "localhost", "::1"}:
            return JSONResponse({"detail": "Use localhost for HTTP development."}, 403)
        if request.method not in {"GET", "HEAD", "OPTIONS"}:
            origin = request.headers.get("origin")
            scheme = "http" if local_http else "https"
            if request.headers.get("x-resolveiq") != "workspace" or (
                origin and origin != f"{scheme}://{request.headers.get('host')}"
            ):
                return JSONResponse({"detail": "Use the same-origin workspace."}, 403)
        response = await call_next(request)
        if request.url.path.startswith("/api/"):
            response.headers["Cache-Control"] = "no-store"
        response.headers["X-Content-Type-Options"] = "nosniff"
        response.headers["X-Frame-Options"] = "DENY"
        response.headers["Referrer-Policy"] = "same-origin"
        return response

    @app.exception_handler(RequestValidationError)
    async def invalid_input(request: Request, exc: RequestValidationError):
        from fastapi.exception_handlers import request_validation_exception_handler

        if request.url.path == "/api/auth/login":
            return JSONResponse({"detail": "Enter a valid username and password."}, 422)
        return await request_validation_exception_handler(request, exc)

    @app.get("/api/health")
    def health(response: Response):
        try:
            with connection(path) as db:
                db.execute("SELECT 1 FROM sessions LIMIT 1").fetchone()
        except DATABASE_ERRORS:
            raise HTTPException(503, "Database unavailable.") from None
        # Only the public readiness signal is readable from the demo's sign-in page.
        response.headers["Access-Control-Allow-Origin"] = "https://legendaryakshat.github.io"
        return {"status": "ok"}

    @app.get("/api/auth/session")
    def session(user: Annotated[User | None, Depends(current_user)]):
        return user

    @app.post("/api/auth/login")
    def login(credentials: Login, request: Request, response: Response):
        user, token = authenticate(
            path, app.state.accounts, credentials, request.cookies.get(COOKIE, "")
        )
        response.set_cookie(
            COOKIE, token, max_age=LIFETIME, httponly=True, secure=not local_http, samesite="strict"
        )
        return user

    @app.post("/api/auth/logout")
    def logout(request: Request, response: Response):
        with connection(path) as db:
            db.execute(
                "DELETE FROM sessions WHERE digest=?", (digest(request.cookies.get(COOKIE, "")),)
            )
        response.delete_cookie(COOKIE, httponly=True, secure=not local_http, samesite="strict")
        return {"signed_out": True}
