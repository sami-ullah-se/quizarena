"""QuizArena: web page and REST API."""
import hmac
import io
import mimetypes
import socket
from contextlib import asynccontextmanager
from pathlib import Path
from typing import Annotated

import psycopg
import psycopg_pool
import redis
import segno
from fastapi import Depends, FastAPI, File, Header, HTTPException, Query, Request, UploadFile
from fastapi.responses import FileResponse, JSONResponse, Response
from fastapi.staticfiles import StaticFiles
from prometheus_client import CONTENT_TYPE_LATEST, generate_latest
from pydantic import BaseModel, Field, StringConstraints

from . import config, db, metrics, rooms
from .questions import MAX_UPLOAD_BYTES, QuestionIn, UploadError, parse_upload

STATIC = Path(__file__).parent / "static"
cache = redis.Redis.from_url(config.REDIS_URL, decode_responses=True, socket_timeout=3, socket_connect_timeout=3)


mimetypes.add_type("font/woff2", ".woff2")


class Static(StaticFiles):
    """Browsers check for a new version each time, so a deploy never mixes old and new files."""

    def file_response(self, *args, **kwargs):
        response = super().file_response(*args, **kwargs)
        response.headers["Cache-Control"] = "no-cache"
        return response


@asynccontextmanager
async def lifespan(app):
    db.start()
    yield
    db.pool.close()
    cache.close()


app = FastAPI(title="QuizArena", version=config.APP_VERSION, lifespan=lifespan)
app.middleware("http")(metrics.measure)
app.mount("/static", Static(directory=STATIC), name="static")


# --- Errors: always JSON with one "detail" message ---------------------------------


@app.exception_handler(rooms.GameError)
def game_error(request, err):
    return JSONResponse({"detail": err.message}, status_code=err.status)


@app.exception_handler(redis.RedisError)
@app.exception_handler(psycopg.OperationalError)
@app.exception_handler(psycopg_pool.PoolTimeout)
def service_down(request, err):
    return JSONResponse({"detail": "A backing service is not reachable. Try again shortly."}, status_code=503)


# --- Request bodies -------------------------------------------------------------------

Code = Annotated[str, StringConstraints(pattern=r"^QZ-\d{4}$")]
Name = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=20, pattern=r"^[\w .-]+$")]


class RoomIn(BaseModel):
    category: str = config.MIXED
    solo: bool = False  # True: only the creator plays
    lobby: bool = False  # True: friends gather first, then a player starts the game
    questions: Annotated[int, Field(ge=config.MIN_QUESTIONS, le=config.MAX_QUESTIONS,
                                    multiple_of=config.QUESTION_STEP)] = config.MIN_QUESTIONS


class JoinIn(BaseModel):
    name: Name


class AnswerIn(BaseModel):
    question_id: int
    choice: Annotated[int, Field(ge=0, le=3)]


def require_admin(x_admin_key: Annotated[str, Header()] = ""):
    if not config.ADMIN_KEY or not hmac.compare_digest(x_admin_key.encode(), config.ADMIN_KEY.encode()):
        raise HTTPException(403, "The admin key is missing or wrong.")


def player_token(x_player_token: Annotated[str, Header()] = ""):
    return x_player_token


# --- Page, health, metrics --------------------------------------------------------------


@app.get("/", include_in_schema=False)
def index():
    return FileResponse(STATIC / "index.html", headers={"Cache-Control": "no-cache"})


@app.get("/livez")
def livez():
    """The process is running. Used by the liveness probe; it does not check other services."""
    return {"status": "ok"}


@app.get("/healthz")
def healthz():
    """PostgreSQL and Redis both answer. Used by the readiness probe."""
    checks = {}
    for name, check in (("postgres", db.ping), ("redis", cache.ping)):
        try:
            check()
            checks[name] = "ok"
        except Exception:
            checks[name] = "unreachable"
    healthy = all(value == "ok" for value in checks.values())
    body = {"status": "ok" if healthy else "error", **checks, "version": config.APP_VERSION}
    return JSONResponse(body, status_code=200 if healthy else 503)


@app.get("/metrics", include_in_schema=False)
def prometheus_metrics():
    return Response(generate_latest(), media_type=CONTENT_TYPE_LATEST)


@app.get("/api/info")
def info():
    return {"version": config.APP_VERSION, "pod": socket.gethostname(), "seconds_per_question": config.QUESTION_SECONDS,
            "public_url": config.PUBLIC_URL}


# --- Questions ------------------------------------------------------------------------------


@app.get("/api/categories")
def categories():
    return db.category_counts()


@app.get("/api/questions")
def list_questions(category: str | None = None, limit: Annotated[int, Query(ge=1, le=500)] = 100):
    """Question texts without the answers."""
    return db.list_questions(category, limit)


@app.post("/api/questions", status_code=201, dependencies=[Depends(require_admin)])
def add_question(question: QuestionIn):
    added = db.add_questions([question.model_dump()])
    if not added:
        raise HTTPException(409, "This question already exists.")
    metrics.QUESTIONS_ADDED.labels("form").inc()
    return {"added": 1}


@app.post("/api/questions/upload", dependencies=[Depends(require_admin)])
async def upload_questions(file: UploadFile = File(...)):
    data = await file.read(MAX_UPLOAD_BYTES + 1)
    try:
        questions = parse_upload(file.filename, data)
    except UploadError as err:
        raise HTTPException(400, str(err)) from None
    added = db.add_questions(questions)
    metrics.QUESTIONS_ADDED.labels("upload").inc(added)
    return {"added": added, "skipped_duplicates": len(questions) - added}


# --- Rooms and playing -------------------------------------------------------------------------


@app.post("/api/rooms", status_code=201)
def create_room(body: RoomIn):
    code = rooms.create_room(cache, body.category, body.solo, body.lobby, body.questions)
    metrics.ROOMS.inc()
    return {"code": code}


@app.get("/api/rooms/{code}")
def room(code: Code):
    meta = rooms.room_meta(cache, code)
    return {"code": code, **meta, "started": rooms.started(cache, code, meta),
            "players": rooms.leaderboard(cache, code, top=config.MAX_PLAYERS)}


@app.post("/api/rooms/{code}/join", status_code=201)
def join_room(code: Code, body: JoinIn):
    return {"token": rooms.join(cache, code, body.name), "name": body.name}


@app.get("/api/rooms/{code}/qr.svg")
def room_qr(code: Code, request: Request):
    """A QR code of the invite link, so phones can join without typing."""
    rooms.room_meta(cache, code)
    base = config.PUBLIC_URL or str(request.base_url).rstrip("/")
    out = io.BytesIO()
    segno.make(f"{base}/#join/{code}", error="m").save(out, kind="svg", scale=6, border=2, light="#fff", omitsize=True)
    return Response(out.getvalue(), media_type="image/svg+xml")


@app.post("/api/rooms/{code}/start")
def start_room(code: Code, token: Annotated[str, Depends(player_token)]):
    rooms.player(cache, code, token)
    rooms.start(cache, code)
    return {"started": True}


@app.post("/api/rooms/{code}/leave")
def leave_room(code: Code, token: Annotated[str, Depends(player_token)]):
    rooms.leave(cache, code, token, rooms.player(cache, code, token))
    return {"left": True}


@app.post("/api/rooms/{code}/next")
def next_question(code: Code, token: Annotated[str, Depends(player_token)]):
    return rooms.next_question(cache, code, rooms.player(cache, code, token))


@app.post("/api/rooms/{code}/answer")
def submit_answer(code: Code, body: AnswerIn, token: Annotated[str, Depends(player_token)]):
    name = rooms.player(cache, code, token)
    result = rooms.answer(cache, code, name, body.question_id, body.choice)
    metrics.ANSWERS.labels("correct" if result["correct"] else "wrong").inc()
    return result


@app.get("/api/rooms/{code}/leaderboard")
def leaderboard(code: Code):
    return rooms.leaderboard(cache, code)


@app.get("/api/history")
def history(limit: Annotated[int, Query(ge=1, le=100)] = 20):
    return db.history(limit)


@app.get("/api/leaderboard")
def all_time_leaderboard(category: str | None = None, limit: Annotated[int, Query(ge=1, le=50)] = 10):
    return db.top_players(category, limit)


@app.delete("/api/history", dependencies=[Depends(require_admin)])
def clear_history():
    return {"deleted": db.clear_history()}
