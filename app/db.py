"""PostgreSQL: connection pool, schema, and the few queries the app needs."""
import time
from pathlib import Path

import psycopg
from psycopg.rows import dict_row
from psycopg_pool import ConnectionPool

from . import config
from .seed_data import seed_questions

pool = ConnectionPool(
    config.DATABASE_URL,
    min_size=1,
    max_size=5,
    open=False,
    kwargs={"row_factory": dict_row, "connect_timeout": 3},
    check=ConnectionPool.check_connection,  # drop connections that died, e.g. after a DB restart
)

SCHEMA_LOCK = 418


def start(attempts=30):
    """Open the pool, create the tables and add the sample questions.

    Several pods may start together. An advisory lock makes them take turns.
    """
    for attempt in range(1, attempts + 1):
        try:
            psycopg.connect(config.DATABASE_URL, connect_timeout=3).close()
            break
        except psycopg.OperationalError as err:  # the database may still be starting
            print(f"Database not ready ({attempt}/{attempts}): {err}", flush=True)
            time.sleep(2)
    else:
        raise RuntimeError("The database did not become ready.")
    pool.open(wait=True, timeout=30)

    with pool.connection() as conn:
        conn.execute("SELECT pg_advisory_xact_lock(%s)", (SCHEMA_LOCK,))
        conn.execute((Path(__file__).parent / "schema.sql").read_text())
        added = insert_questions(conn, seed_questions(), update=True)
    print(f"Database ready. {added} sample questions added or updated.", flush=True)


UPDATE = """(lower(question)) DO UPDATE SET (category, topic, options, answer, difficulty)
    = (EXCLUDED.category, EXCLUDED.topic, EXCLUDED.options, EXCLUDED.answer, EXCLUDED.difficulty)
    WHERE (questions.category, questions.topic, questions.options, questions.answer, questions.difficulty)
    IS DISTINCT FROM (EXCLUDED.category, EXCLUDED.topic, EXCLUDED.options, EXCLUDED.answer, EXCLUDED.difficulty)"""


def insert_questions(conn, questions, update=False):
    """Insert validated questions. Returns how many rows changed.

    Duplicates are skipped, or corrected with update=True (the sample questions of a new version)."""
    added = 0
    for q in questions:
        cur = conn.execute(
            """INSERT INTO questions (category, topic, question, options, answer, difficulty)
               VALUES (%s, %s, %s, %s, %s, %s) ON CONFLICT """ + (UPDATE if update else "DO NOTHING"),
            (q["category"], q["topic"], q["question"], q["options"], q["answer"],
             q.get("difficulty", "Medium")),
        )
        added += cur.rowcount
    return added


def add_questions(questions):
    with pool.connection() as conn:
        return insert_questions(conn, questions)


def category_counts():
    with pool.connection() as conn:
        rows = conn.execute("SELECT category, count(*) AS count FROM questions GROUP BY category").fetchall()
    counts = {row["category"]: row["count"] for row in rows}
    return [{"name": name, "count": counts.get(name, 0)} for name in config.CATEGORIES]


def question_ids(category):
    with pool.connection() as conn:
        if category == config.MIXED:
            rows = conn.execute("SELECT id FROM questions").fetchall()
        else:
            rows = conn.execute("SELECT id FROM questions WHERE category = %s", (category,)).fetchall()
    return [row["id"] for row in rows]


def question_ids_by_difficulty(category):
    with pool.connection() as conn:
        rows = conn.execute(
            """SELECT difficulty, array_agg(id) AS ids FROM questions
               WHERE %(category)s = %(mixed)s OR category = %(category)s GROUP BY difficulty""",
            {"category": category, "mixed": config.MIXED},
        ).fetchall()
    return [row["ids"] for row in rows]


def get_question(question_id):
    with pool.connection() as conn:
        return conn.execute(
            "SELECT id, category, topic, question, options, answer, difficulty FROM questions WHERE id = %s",
            (question_id,),
        ).fetchone()


def get_questions(question_ids):
    with pool.connection() as conn:
        rows = conn.execute(
            "SELECT id, category, topic, question, options, answer, difficulty FROM questions WHERE id = ANY(%s)",
            (question_ids,),
        ).fetchall()
    return {row["id"]: row for row in rows}


def list_questions(category=None, limit=100):
    with pool.connection() as conn:
        return conn.execute(
            """SELECT id, category, topic, question FROM questions
               WHERE %(category)s::text IS NULL OR category = %(category)s
               ORDER BY id DESC LIMIT %(limit)s""",
            {"category": category, "limit": limit},
        ).fetchall()


def save_result(room_code, category, player, score, correct, total):
    with pool.connection() as conn:
        conn.execute(
            """INSERT INTO match_results (room_code, category, player, score, correct, total)
               VALUES (%s, %s, %s, %s, %s, %s)""",
            (room_code, category, player, score, correct, total),
        )


def history(limit=20):
    with pool.connection() as conn:
        return conn.execute(
            """SELECT room_code, category, player, score, correct, total, finished_at
               FROM match_results ORDER BY finished_at DESC, id DESC LIMIT %s""",
            (limit,),
        ).fetchall()


def top_players(category=None, limit=10):
    """Best game of each player name, then accuracy over all their games."""
    with pool.connection() as conn:
        return conn.execute(
            """SELECT player, max(score) AS best, count(*) AS games,
                      round(100.0 * sum(correct) / sum(total))::int AS accuracy
               FROM match_results WHERE %(category)s::text IS NULL OR category = %(category)s
               GROUP BY player ORDER BY best DESC, accuracy DESC, games DESC, player LIMIT %(limit)s""",
            {"category": category, "limit": limit},
        ).fetchall()


def clear_history():
    """Delete all finished match results. Returns how many rows were deleted."""
    with pool.connection() as conn:
        return conn.execute("DELETE FROM match_results").rowcount


def ping():
    with pool.connection(timeout=3) as conn:
        conn.execute("SELECT 1")

