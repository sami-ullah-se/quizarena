"""Rooms, question delivery and the leaderboard. All live game state is in Redis.

Keys of one room (all expire after ROOM_TTL_SECONDS):
  room:{code}                    JSON with category, number of questions and player limit
  room:{code}:tokens / :names    player token -> name, and name -> token
  room:{code}:queue:{name}       the player's shuffled question IDs (a list)
  room:{code}:current:{name}     the question the player sees now (expires with the timer)
  room:{code}:lock:{question}    who holds this question now (expires with the timer)
  room:{code}:board              the leaderboard (a sorted set)
  room:{code}:stats:{name}       answered and correct counts
  room:{code}:asked:{name}       question IDs in the order the player saw them (a list)
  room:{code}:answers:{name}     question ID -> "choice:1" (right) or "choice:0" (wrong)
  room:{code}:started            set when a room with a lobby starts
"""
import json
import random
import secrets
from itertools import zip_longest

from redis import Redis

from . import config, db

# Delete a lock only if this player still holds it.
RELEASE = "if redis.call('GET', KEYS[1]) == ARGV[1] then return redis.call('DEL', KEYS[1]) end return 0"


class GameError(Exception):
    def __init__(self, status, message):
        super().__init__(message)
        self.status = status
        self.message = message


def new_code():
    return f"QZ-{secrets.randbelow(9000) + 1000}"


def create_room(r: Redis, category, solo=False, lobby=False, total=config.MIN_QUESTIONS):
    """A room for friends, or a solo room that only its creator can join.

    With a lobby, nobody gets a question before a player starts the game."""
    if category != config.MIXED and category not in config.CATEGORIES:
        raise GameError(400, f"Choose one of: {', '.join(config.CATEGORIES + [config.MIXED])}.")
    available = len(db.question_ids(category))
    if available < total:
        raise GameError(409, f"{category} has only {available} questions, but this quiz needs at least {total}. "
                             "Choose fewer, or another category.")
    meta = json.dumps({"category": category, "total": total, "max_players": 1 if solo else config.MAX_PLAYERS,
                       "lobby": lobby and not solo})
    for _ in range(20):
        code = new_code()
        if r.set(f"room:{code}", meta, nx=True, ex=config.ROOM_TTL_SECONDS):
            return code
    raise GameError(503, "No free room code. Try again.")


def room_meta(r: Redis, code):
    raw = r.get(f"room:{code}")
    if raw is None:
        raise GameError(404, "No room has this code. Rooms close after two hours.")
    return json.loads(raw)


def _pick(category, total):
    """Random questions with easy, medium and hard in equal parts, as far as the bank has them."""
    pools = db.question_ids_by_difficulty(category)
    for pool in pools:
        random.shuffle(pool)
    random.shuffle(pools)
    picked = [i for row in zip_longest(*pools) for i in row if i is not None][:total]
    random.shuffle(picked)
    return picked


def started(r: Redis, code, meta):
    return not meta.get("lobby") or r.exists(f"room:{code}:started") == 1


def start(r: Redis, code):
    """Any player may start, so a room never gets stuck when its creator leaves."""
    if r.hlen(f"room:{code}:names") < config.MIN_PLAYERS:
        raise GameError(409, "Wait until another player has joined.")
    r.set(f"room:{code}:started", 1, ex=config.ROOM_TTL_SECONDS)


def leave(r: Redis, code, token, name):
    """Leaving the lobby frees the place and the name. After the start, the score stays on the board."""
    if started(r, code, room_meta(r, code)):
        return
    key = f"room:{code}"
    with r.pipeline() as pipe:
        pipe.hdel(f"{key}:tokens", token)
        pipe.hdel(f"{key}:names", name)
        pipe.zrem(f"{key}:board", name)
        pipe.delete(f"{key}:queue:{name}", f"{key}:stats:{name}")
        pipe.execute()


def join(r: Redis, code, name):
    meta = room_meta(r, code)
    key = f"room:{code}"
    limit = meta.get("max_players", config.MAX_PLAYERS)
    if r.hlen(f"{key}:names") >= limit:
        raise GameError(409, "This is a solo game." if limit == 1 else f"The room is full ({limit} players).")
    token = secrets.token_urlsafe(16)
    if not r.hsetnx(f"{key}:names", name, token):
        raise GameError(409, "Somebody in this room already has this name.")

    # Every player gets their own random order, so friends rarely want the same question.
    ids = _pick(meta["category"], meta["total"])
    ttl = config.ROOM_TTL_SECONDS
    with r.pipeline() as pipe:
        pipe.hset(f"{key}:tokens", token, name)
        pipe.rpush(f"{key}:queue:{name}", *ids)
        pipe.zadd(f"{key}:board", {name: 0}, nx=True)
        pipe.hset(f"{key}:stats:{name}", mapping={"answered": 0, "correct": 0})
        for suffix in ("tokens", "names", f"queue:{name}", "board", f"stats:{name}"):
            pipe.expire(f"{key}:{suffix}", ttl)
        pipe.execute()
    return token


def player(r: Redis, code, token):
    room_meta(r, code)
    name = r.hget(f"room:{code}:tokens", token or "")
    if name is None:
        raise GameError(401, "Join the room first.")
    return name


def next_question(r: Redis, code, name):
    """Give the player a question that nobody else in the room has right now."""
    key = f"room:{code}"
    meta = room_meta(r, code)
    seconds = config.QUESTION_SECONDS
    if not started(r, code, meta):
        return {"status": "lobby"}

    current = r.get(f"{key}:current:{name}")
    if current is not None:  # e.g. the page was reloaded: show the same question again
        return _question_view(int(current), meta, r, key, name, r.ttl(f"{key}:current:{name}"))

    queue = r.lrange(f"{key}:queue:{name}", 0, -1)
    if not queue:
        return _finish(r, code, name, meta)

    for question_id in queue:
        # SET NX succeeds for one player only: this is the lock on the question.
        if not r.set(f"{key}:lock:{question_id}", name, nx=True, ex=seconds):
            continue
        if not r.set(f"{key}:current:{name}", question_id, nx=True, ex=seconds):
            # Another request of the same player was faster. Give the lock back.
            r.eval(RELEASE, 1, f"{key}:lock:{question_id}", name)
            return next_question(r, code, name)
        with r.pipeline() as pipe:
            pipe.lrem(f"{key}:queue:{name}", 1, question_id)
            pipe.rpush(f"{key}:asked:{name}", question_id)
            pipe.expire(f"{key}:asked:{name}", config.ROOM_TTL_SECONDS)
            pipe.execute()
        return _question_view(int(question_id), meta, r, key, name, seconds)

    return {"status": "wait", "message": "Your friends have your remaining questions. Next one in a moment."}


def answer(r: Redis, code, name, question_id, choice):
    key = f"room:{code}"
    current = r.get(f"{key}:current:{name}")
    if current is None or int(current) != question_id:
        raise GameError(409, "Time is up for this question.")
    # DEL returns 1 only once, so a double click cannot score twice.
    if r.delete(f"{key}:current:{name}") == 0:
        raise GameError(409, "This question was already answered.")
    r.eval(RELEASE, 1, f"{key}:lock:{question_id}", name)

    question = db.get_question(question_id)
    correct = choice == question["answer"]
    with r.pipeline() as pipe:
        pipe.hset(f"{key}:answers:{name}", str(question_id), f"{choice}:{int(correct)}")
        pipe.expire(f"{key}:answers:{name}", config.ROOM_TTL_SECONDS)
        pipe.hincrby(f"{key}:stats:{name}", "answered", 1)
        if correct:
            pipe.hincrby(f"{key}:stats:{name}", "correct", 1)
            pipe.zincrby(f"{key}:board", config.POINTS_PER_CORRECT, name)
        pipe.zscore(f"{key}:board", name)
        score = pipe.execute()[-1]
    streak = 0
    for result in reversed(_results(r, key, name)):
        if result["result"] != "right":
            break
        streak += 1
    return {"correct": correct, "correct_choice": question["answer"], "score": int(score or 0), "streak": streak}


def leaderboard(r: Redis, code, top=10):
    room_meta(r, code)
    rows = r.zrevrange(f"room:{code}:board", 0, top - 1, withscores=True)
    return [{"player": name, "score": int(score)} for name, score in rows]


def _results(r, key, name):
    """What happened to each question so far: right, wrong or missed (no answer in time)."""
    answers = r.hgetall(f"{key}:answers:{name}")
    results = []
    for question_id in r.lrange(f"{key}:asked:{name}", 0, -1):
        choice, _, right = answers.get(question_id, "").partition(":")
        results.append({"id": int(question_id), "choice": int(choice) if choice else None,
                        "result": {"1": "right", "0": "wrong"}.get(right, "missed")})
    return results


def _review(r, key, name):
    results = _results(r, key, name)
    questions = db.get_questions([row["id"] for row in results])
    return [{**row, **questions[row["id"]]} for row in results if row["id"] in questions]


def _question_view(question_id, meta, r, key, name, seconds_left):
    question = db.get_question(question_id)
    done = meta["total"] - r.llen(f"{key}:queue:{name}")
    return {
        "status": "question",
        "number": done,
        "total": meta["total"],
        "seconds_left": max(int(seconds_left), 1),
        "results": [row["result"] for row in _results(r, key, name)[:-1]],  # without the open question
        "question": {key_: question[key_] for key_ in ("id", "category", "topic", "question", "options", "difficulty")},
    }


def _finish(r, code, name, meta):
    key = f"room:{code}"
    stats = r.hgetall(f"{key}:stats:{name}")
    score = int(r.zscore(f"{key}:board", name) or 0)
    # Save the result once, even if the page asks again.
    if r.set(f"{key}:saved:{name}", 1, nx=True, ex=config.ROOM_TTL_SECONDS):
        db.save_result(code, meta["category"], name, score, int(stats.get("correct", 0)), meta["total"])
    return {"status": "finished", "score": score, "correct": int(stats.get("correct", 0)), "total": meta["total"],
            "review": _review(r, key, name)}
