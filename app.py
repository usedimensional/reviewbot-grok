"""Reviewbot: a page and JSON API for saved AI code reviews."""

import asyncio
import json
import logging
import os
import sqlite3
import urllib.error
import urllib.request
from contextlib import asynccontextmanager, contextmanager
from datetime import datetime, timezone
from pathlib import Path

from fastapi import FastAPI, HTTPException, Request
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles
from starlette.exceptions import HTTPException as StarletteHTTPException

ROOT = Path(__file__).resolve().parent
STATIC = ROOT / "static"
DB_PATH = ROOT / "reviews.db"
MAX_USER_LEN = 80
MAX_CODE_LEN = 200_000
MAX_REVIEW_LEN = 200_000
MAX_QUERY_LEN = 500
AI_TIMEOUT_SECONDS = 45

log = logging.getLogger("uvicorn.error")


@asynccontextmanager
async def lifespan(_app: FastAPI):
    init_db()
    yield


app = FastAPI(
    title="Reviewbot",
    docs_url=None,
    redoc_url=None,
    openapi_url=None,
    lifespan=lifespan,
)


class AIConfigError(Exception):
    pass


class AIError(Exception):
    pass


def init_db() -> None:
    # isolation_level None keeps this connection out of a transaction so
    # journal_mode can switch to WAL.
    conn = sqlite3.connect(DB_PATH, timeout=10, isolation_level=None)
    try:
        conn.execute("PRAGMA journal_mode = WAL")
        conn.execute(
            """
            CREATE TABLE IF NOT EXISTS reviews (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                user TEXT NOT NULL,
                code TEXT NOT NULL,
                review TEXT NOT NULL,
                created_at TEXT NOT NULL
            )
            """
        )
        conn.execute(
            """
            CREATE INDEX IF NOT EXISTS idx_reviews_user_created
            ON reviews(user, created_at DESC, id DESC)
            """
        )
    finally:
        conn.close()


@contextmanager
def db():
    conn = sqlite3.connect(DB_PATH, timeout=10)
    conn.row_factory = sqlite3.Row
    try:
        conn.execute("PRAGMA busy_timeout = 5000")
        yield conn
        conn.commit()
    except Exception:
        conn.rollback()
        raise
    finally:
        conn.close()


def review_from_row(row: sqlite3.Row) -> dict:
    return {
        "id": row["id"],
        "user": row["user"],
        "code": row["code"],
        "review": row["review"],
        "created_at": row["created_at"],
    }


def normalize_user(user: object) -> str:
    if not isinstance(user, str):
        raise HTTPException(status_code=400, detail="A user name is required.")
    cleaned = user.strip()
    if not cleaned:
        raise HTTPException(status_code=400, detail="A user name is required.")
    if len(cleaned) > MAX_USER_LEN:
        raise HTTPException(status_code=400, detail="That user name is too long.")
    return cleaned


def normalize_code(code: object) -> str:
    if not isinstance(code, str):
        raise HTTPException(status_code=400, detail="Some code is required.")
    if not code.strip():
        raise HTTPException(status_code=400, detail="Some code is required.")
    if len(code) > MAX_CODE_LEN:
        raise HTTPException(status_code=400, detail="That code is too long to review.")
    return code


def normalize_query(query: object) -> str:
    if not isinstance(query, str):
        raise HTTPException(status_code=400, detail="A search query is required.")
    if len(query) > MAX_QUERY_LEN:
        raise HTTPException(status_code=400, detail="That search is too long.")
    return query


def build_prompt(code: str) -> str:
    return (
        "Review the code below for a developer who pasted it into Reviewbot.\n"
        "Write a direct code review in plain text.\n"
        "Cover correctness, bugs, security issues, and missing edge cases.\n"
        "Name specific snippets when you can, and suggest concrete fixes.\n"
        "Skip generic praise. Do not repeat the whole program back.\n\n"
        "Code:\n"
        f"{code}"
    )


def call_ai(prompt: str) -> str:
    url = os.environ.get("AI_URL", "").strip()
    if not url:
        raise AIConfigError("AI_URL is not set.")
    parsed = urllib.request.urlparse(url)
    if parsed.scheme not in {"http", "https"} or not parsed.netloc:
        raise AIConfigError("AI_URL must be an http or https address.")

    payload = json.dumps({"prompt": prompt}).encode("utf-8")
    request = urllib.request.Request(
        url,
        data=payload,
        headers={"Content-Type": "application/json", "Accept": "application/json"},
        method="POST",
    )
    try:
        with urllib.request.urlopen(request, timeout=AI_TIMEOUT_SECONDS) as response:
            raw = response.read(MAX_REVIEW_LEN + 1)
    except urllib.error.HTTPError as exc:
        raise AIError(f"The review service returned HTTP {exc.code}.") from None
    except urllib.error.URLError as exc:
        if isinstance(exc.reason, TimeoutError):
            raise AIError("The review service timed out.") from None
        raise AIError("The review service could not be reached.") from None
    except TimeoutError:
        raise AIError("The review service timed out.") from None

    if len(raw) > MAX_REVIEW_LEN:
        raise AIError("The review service returned a response that is too large.")
    try:
        data = json.loads(raw.decode("utf-8"))
    except (UnicodeDecodeError, json.JSONDecodeError):
        raise AIError("The review service returned an unreadable response.") from None
    text = data.get("text") if isinstance(data, dict) else None
    if not isinstance(text, str) or not text.strip():
        raise AIError("The review service returned an empty review.")
    text = text.strip()
    if len(text) > MAX_REVIEW_LEN:
        raise AIError("The review service returned a review that is too large.")
    return text


def insert_review(user: str, code: str, review: str) -> dict:
    created_at = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%S.%fZ")
    with db() as conn:
        cursor = conn.execute(
            """
            INSERT INTO reviews (user, code, review, created_at)
            VALUES (?, ?, ?, ?)
            """,
            (user, code, review, created_at),
        )
        review_id = cursor.lastrowid
        row = conn.execute(
            """
            SELECT id, user, code, review, created_at
            FROM reviews
            WHERE id = ?
            """,
            (review_id,),
        ).fetchone()
    return review_from_row(row)


def list_reviews(user: str) -> list[dict]:
    with db() as conn:
        rows = conn.execute(
            """
            SELECT id, user, code, review, created_at
            FROM reviews
            WHERE user = ?
            ORDER BY created_at DESC, id DESC
            """,
            (user,),
        ).fetchall()
    return [review_from_row(row) for row in rows]


def search_reviews(user: str, query: str) -> list[dict]:
    with db() as conn:
        rows = conn.execute(
            """
            SELECT id, user, code, review, created_at
            FROM reviews
            WHERE user = ?
              AND (
                instr(lower(code), lower(?)) > 0
                OR instr(lower(review), lower(?)) > 0
              )
            ORDER BY created_at DESC, id DESC
            """,
            (user, query, query),
        ).fetchall()
    return [review_from_row(row) for row in rows]


def get_review(review_id: int) -> dict | None:
    with db() as conn:
        row = conn.execute(
            """
            SELECT id, user, code, review, created_at
            FROM reviews
            WHERE id = ?
            """,
            (review_id,),
        ).fetchone()
    if row is None:
        return None
    return review_from_row(row)


@app.middleware("http")
async def harden(request: Request, call_next):
    response = await call_next(request)
    response.headers["X-Content-Type-Options"] = "nosniff"
    if request.url.path.startswith("/api/"):
        response.headers["Cache-Control"] = "no-store"
    return response


@app.exception_handler(StarletteHTTPException)
async def http_error(_request: Request, exc: StarletteHTTPException):
    message = exc.detail if isinstance(exc.detail, str) else "Request failed."
    return JSONResponse({"error": message}, status_code=exc.status_code)


@app.get("/")
def index():
    response = FileResponse(STATIC / "index.html", media_type="text/html; charset=utf-8")
    response.headers["Cache-Control"] = "no-cache"
    return response


@app.post("/api/reviews")
async def create_review(request: Request):
    try:
        body = await request.json()
    except Exception:
        raise HTTPException(status_code=400, detail="Send a JSON object with user and code.") from None
    if not isinstance(body, dict):
        raise HTTPException(status_code=400, detail="Send a JSON object with user and code.")
    user = normalize_user(body.get("user"))
    code = normalize_code(body.get("code"))
    try:
        review = await asyncio.to_thread(call_ai, build_prompt(code))
    except AIConfigError as exc:
        log.error("%s", exc)
        raise HTTPException(status_code=500, detail=str(exc)) from None
    except AIError as exc:
        log.warning("AI review failed: %s", exc)
        raise HTTPException(status_code=502, detail=str(exc)) from None
    try:
        saved = insert_review(user, code, review)
    except sqlite3.Error:
        log.exception("database write failed")
        raise HTTPException(status_code=500, detail="Could not save the review.") from None
    return JSONResponse(saved, status_code=201)


@app.get("/api/reviews")
def list_reviews_route(user: str | None = None):
    if user is None:
        raise HTTPException(status_code=400, detail="A user name is required.")
    return {"reviews": list_reviews(normalize_user(user))}


@app.get("/api/reviews/{review_id}")
def get_review_route(review_id: str):
    if not review_id.isdigit() or len(review_id) > 18:
        raise HTTPException(status_code=404, detail="No review with that id.")
    found = get_review(int(review_id))
    if found is None:
        raise HTTPException(status_code=404, detail="No review with that id.")
    return found


@app.get("/api/search")
def search_route(user: str | None = None, q: str | None = None):
    if user is None:
        raise HTTPException(status_code=400, detail="A user name is required.")
    if q is None:
        raise HTTPException(status_code=400, detail="A search query is required.")
    return {"reviews": search_reviews(normalize_user(user), normalize_query(q))}


app.mount("/static", StaticFiles(directory=STATIC), name="static")
