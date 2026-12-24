"""Checks of question input. These need no database."""
import json

import pytest

from app.questions import QuestionIn, UploadError, parse_upload
from app.seed_data import seed_questions

HEADER = "category,topic,question,option_a,option_b,option_c,option_d,answer\n"
GOOD_ROW = "DevOps,Docker,Which command lists running containers?,docker ps,docker run,docker rm,docker pull,A\n"


def test_every_sample_question_is_valid():
    questions = seed_questions()
    assert len(questions) >= 48
    for question in questions:
        QuestionIn.model_validate(question)


def test_csv_upload():
    [question] = parse_upload("q.csv", (HEADER + GOOD_ROW).encode())
    assert question["options"][0] == "docker ps"
    assert question["answer"] == 0


def test_json_upload():
    body = [{"category": "Computer Science", "topic": "Networking", "question": "Which port does SSH use?",
             "options": ["22", "80", "443", "25"], "answer": 0}]
    assert parse_upload("q.json", json.dumps(body).encode())[0]["topic"] == "Networking"


@pytest.mark.parametrize(
    "filename, content, message",
    [
        ("q.txt", HEADER + GOOD_ROW, ".json or a .csv"),
        ("q.csv", "wrong,header\n", "first CSV line"),
        ("q.csv", HEADER, "no questions"),
        ("q.csv", HEADER + GOOD_ROW.replace(",A\n", ",E\n"), "Question 1"),
        ("q.csv", HEADER + GOOD_ROW + GOOD_ROW.replace("DevOps", "Cooking"), "Question 2"),
        ("q.csv", HEADER + GOOD_ROW.replace("docker rm", "docker ps"), "different"),
        ("q.json", '{"not": "a list"}', "list of questions"),
        ("q.json", "[{", "not valid"),
        ("q.json", '[{"category": "DevOps"}]', "Question 1"),
    ],
)
def test_bad_uploads_are_refused(filename, content, message):
    with pytest.raises(UploadError, match=message):
        parse_upload(filename, content.encode())


def test_large_files_are_refused():
    with pytest.raises(UploadError, match="1 MB"):
        parse_upload("q.csv", b"x" * 1_000_001)


def test_answer_must_be_a_number_from_0_to_3():
    body = {"category": "DevOps", "topic": "t", "question": "A question?", "options": ["a", "b", "c", "d"]}
    for answer in (-1, 4, "1", True):
        with pytest.raises(ValueError):
            QuestionIn.model_validate({**body, "answer": answer})


def test_sample_questions_are_mixed_and_length_does_not_give_the_answer_away():
    questions = seed_questions()
    for category in {q["category"] for q in questions}:
        rows = [q for q in questions if q["category"] == category]
        assert len(rows) == 35
        for level in ("Easy", "Medium", "Hard"):
            assert sum(q["difficulty"] == level for q in rows) >= 9, (category, level)
        longest = [q for q in rows if len(q["options"][q["answer"]]) > max(
            len(o) for i, o in enumerate(q["options"]) if i != q["answer"])]
        assert len(longest) <= 14, (category, [q["question"] for q in longest])
