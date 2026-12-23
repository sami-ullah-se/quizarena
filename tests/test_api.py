import time
import uuid
from concurrent.futures import ThreadPoolExecutor

from app import config, db

from .conftest import ADMIN, join


def answer(client, code, headers, question, choice):
    return client.post(f"/api/rooms/{code}/answer", json={"question_id": question["id"], "choice": choice}, headers=headers)


def next_question(client, code, headers):
    response = client.post(f"/api/rooms/{code}/next", headers=headers)
    assert response.status_code == 200, response.text
    return response.json()


def test_health_checks_postgres_and_redis(client):
    body = client.get("/healthz").json()
    assert body["postgres"] == "ok" and body["redis"] == "ok"
    assert client.get("/livez").status_code == 200


def test_all_four_categories_have_sample_questions(client):
    counts = {row["name"]: row["count"] for row in client.get("/api/categories").json()}
    assert set(counts) == set(config.CATEGORIES)
    assert all(count >= 12 for count in counts.values())


def test_questions_are_listed_without_answers(client):
    rows = client.get("/api/questions?category=DevOps&limit=5").json()
    assert len(rows) == 5 and "answer" not in rows[0]


def test_room_codes_look_like_QZ_and_four_digits(client, room):
    assert room.startswith("QZ-") and len(room) == 7 and room[3:].isdigit()
    assert client.get("/api/rooms/QZ-0000").status_code == 404
    assert client.get("/api/rooms/hello").status_code == 422


def test_unknown_category_is_refused(client):
    assert client.post("/api/rooms", json={"category": "Cooking"}).status_code == 400


def test_names_are_unique_per_room(client, room):
    join(client, room, "Ali")
    assert client.post(f"/api/rooms/{room}/join", json={"name": "Ali"}).status_code == 409
    assert client.post(f"/api/rooms/{room}/join", json={"name": "bad:name"}).status_code == 422


def test_players_never_hold_the_same_question_at_the_same_time(client, room):
    players = [join(client, room, f"Player {n}") for n in range(5)]
    with ThreadPoolExecutor(max_workers=5) as pool:
        results = list(pool.map(lambda headers: next_question(client, room, headers), players))
    held = [r["question"]["id"] for r in results if r["status"] == "question"]
    assert len(held) == len(set(held))
    assert len(held) >= 3


def test_correct_answer_scores_and_cannot_be_sent_twice(client, room):
    headers = join(client, room, "Sara")
    question = next_question(client, room, headers)["question"]
    right = db.get_question(question["id"])["answer"]

    first = answer(client, room, headers, question, right)
    assert first.json() == {"correct": True, "correct_choice": right, "score": config.POINTS_PER_CORRECT}
    assert answer(client, room, headers, question, right).status_code == 409


def test_leaderboard_is_sorted_by_score(client, room):
    winner, loser = join(client, room, "Winner"), join(client, room, "Loser")
    for headers, correct in ((winner, True), (loser, False)):
        question = next_question(client, room, headers)["question"]
        right = db.get_question(question["id"])["answer"]
        answer(client, room, headers, question, right if correct else (right + 1) % 4)
    board = client.get(f"/api/rooms/{room}/leaderboard").json()
    assert board == [{"player": "Winner", "score": 10}, {"player": "Loser", "score": 0}]


def test_reloading_shows_the_same_question(client, room):
    headers = join(client, room, "Reloader")
    first = next_question(client, room, headers)
    assert next_question(client, room, headers)["question"]["id"] == first["question"]["id"]


def test_late_answers_are_refused(client, room, monkeypatch):
    monkeypatch.setattr(config, "QUESTION_SECONDS", 1)
    headers = join(client, room, "Slow")
    question = next_question(client, room, headers)["question"]
    time.sleep(2.2)
    assert answer(client, room, headers, question, 0).status_code == 409
    assert next_question(client, room, headers)["number"] == 2  # the missed question is gone


def test_a_student_alone_answers_exactly_10_questions(client):
    code = client.post("/api/rooms", json={"category": "Machine Learning", "solo": True}).json()["code"]
    headers = join(client, code, "Finisher")
    seen = set()
    for number in range(1, 11):
        shown = next_question(client, code, headers)
        assert (shown["number"], shown["total"]) == (number, 10)
        seen.add(shown["question"]["id"])
        answer(client, code, headers, shown["question"], db.get_question(shown["question"]["id"])["answer"])
    assert len(seen) == 10  # no question twice
    finished = next_question(client, code, headers)
    assert finished == {"status": "finished", "score": 100, "correct": 10, "total": 10}
    next_question(client, code, headers)  # asking again must not save twice
    saved = [row for row in client.get("/api/history?limit=100").json() if row["room_code"] == code]
    assert len(saved) == 1 and saved[0]["score"] == 100


def test_nobody_else_can_join_a_solo_game(client):
    code = client.post("/api/rooms", json={"category": "Mixed", "solo": True}).json()["code"]
    join(client, code, "Alone")
    response = client.post(f"/api/rooms/{code}/join", json={"name": "Intruder"})
    assert response.status_code == 409 and "solo" in response.json()["detail"]


def test_every_player_in_a_room_gets_10_questions(client, room):
    for name in ("One", "Two", "Three"):
        assert next_question(client, room, join(client, room, name))["total"] == 10


def test_a_category_needs_at_least_10_questions(client, monkeypatch):
    monkeypatch.setattr(db, "question_ids", lambda category: list(range(9)))
    response = client.post("/api/rooms", json={"category": "DevOps"})
    assert response.status_code == 409 and "at least 10" in response.json()["detail"]


def test_only_the_admin_clears_the_results(client):
    db.save_result("QZ-1234", "DevOps", "Cleared", 30, 3, 10)
    assert client.delete("/api/history").status_code == 403
    assert client.delete("/api/history", headers={"X-Admin-Key": "wrong"}).status_code == 403
    assert client.get("/api/history").json() != []

    response = client.delete("/api/history", headers=ADMIN)
    assert response.status_code == 200 and response.json()["deleted"] >= 1
    assert client.get("/api/history").json() == []


def test_playing_needs_a_token(client, room):
    assert client.post(f"/api/rooms/{room}/next").status_code == 401
    assert client.post(f"/api/rooms/{room}/next", headers={"X-Player-Token": "made-up"}).status_code == 401


def test_only_the_admin_adds_questions(client):
    body = {"category": "Artificial Intelligence", "topic": "Search", "question": f"Is A* a best-first search? ({uuid.uuid4().hex[:8]})",
            "options": ["Yes", "No", "Only with h = 0", "Only on trees"], "answer": 0}
    assert client.post("/api/questions", json=body).status_code == 403
    assert client.post("/api/questions", json=body, headers={"X-Admin-Key": "wrong"}).status_code == 403
    assert client.post("/api/questions", json=body, headers=ADMIN).status_code == 201
    assert client.post("/api/questions", json=body, headers=ADMIN).status_code == 409


def test_csv_upload_skips_duplicates(client):
    csv = ("category,topic,question,option_a,option_b,option_c,option_d,answer\n"
           f"Computer Science,Networking,Which port does SSH use? ({uuid.uuid4().hex[:8]}),22,21,23,25,A\n")
    files = {"file": ("questions.csv", csv.encode(), "text/csv")}
    assert client.post("/api/questions/upload", files=files, headers=ADMIN).json() == {"added": 1, "skipped_duplicates": 0}
    assert client.post("/api/questions/upload", files=files, headers=ADMIN).json() == {"added": 0, "skipped_duplicates": 1}
    bad = {"file": ("questions.csv", b"nonsense", "text/csv")}
    assert client.post("/api/questions/upload", files=bad, headers=ADMIN).status_code == 400


def test_metrics(client, room):
    text = client.get("/metrics").text
    assert "quizarena_rooms_created_total" in text
    assert 'route="/api/rooms"' in text
