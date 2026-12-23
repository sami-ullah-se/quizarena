"""Checking new questions, from the form or from a JSON/CSV upload."""
import csv
import io
import json
from typing import Annotated

from pydantic import BaseModel, Field, StringConstraints, ValidationError, field_validator

from .config import CATEGORIES

MAX_UPLOAD_BYTES = 1_000_000
MAX_UPLOAD_ROWS = 500
CSV_COLUMNS = ["category", "topic", "question", "option_a", "option_b", "option_c", "option_d", "answer"]

Text = lambda low, high: Annotated[str, StringConstraints(strip_whitespace=True, min_length=low, max_length=high)]  # noqa: E731


class QuestionIn(BaseModel):
    category: str
    topic: Text(1, 40)
    question: Text(5, 300)
    options: Annotated[list[Text(1, 120)], Field(min_length=4, max_length=4)]
    answer: Annotated[int, Field(ge=0, le=3, strict=True)]  # index of the correct option: 0 = A

    @field_validator("category")
    @classmethod
    def known_category(cls, value):
        if value not in CATEGORIES:
            raise ValueError(f"must be one of: {', '.join(CATEGORIES)}")
        return value

    @field_validator("options")
    @classmethod
    def different_options(cls, value):
        if len({option.lower() for option in value}) != 4:
            raise ValueError("the four options must be different")
        return value


class UploadError(ValueError):
    """The whole file is refused. The message names every bad row."""


def parse_upload(filename, data):
    """Return a list of valid questions, or raise UploadError. Nothing is saved if one row is bad."""
    if len(data) > MAX_UPLOAD_BYTES:
        raise UploadError("The file is larger than 1 MB.")
    try:
        text = data.decode("utf-8-sig")
    except UnicodeDecodeError:
        raise UploadError("The file must be UTF-8 text.") from None

    name = (filename or "").lower()
    if name.endswith(".json"):
        rows = _json_rows(text)
    elif name.endswith(".csv"):
        rows = _csv_rows(text)
    else:
        raise UploadError("Upload a .json or a .csv file.")

    if not rows:
        raise UploadError("The file contains no questions.")
    if len(rows) > MAX_UPLOAD_ROWS:
        raise UploadError(f"At most {MAX_UPLOAD_ROWS} questions per file.")

    questions, errors = [], []
    for number, row in enumerate(rows, start=1):
        try:
            questions.append(QuestionIn.model_validate(row).model_dump())
        except ValidationError as err:
            problems = "; ".join(f"{'.'.join(map(str, e['loc'])) or 'row'}: {e['msg']}" for e in err.errors())
            errors.append(f"Question {number}: {problems}")
    if errors:
        raise UploadError(" | ".join(errors[:10]))
    return questions


def _json_rows(text):
    try:
        rows = json.loads(text)
    except json.JSONDecodeError as err:
        raise UploadError(f"The JSON is not valid: {err}") from None
    if not isinstance(rows, list):
        raise UploadError("The JSON must be a list of questions.")
    return rows


def _csv_rows(text):
    reader = csv.DictReader(io.StringIO(text))
    if reader.fieldnames is None or [f.strip().lower() for f in reader.fieldnames] != CSV_COLUMNS:
        raise UploadError("The first CSV line must be: " + ",".join(CSV_COLUMNS))
    rows = []
    for row in reader:
        row = {key.strip().lower(): (value or "").strip() for key, value in row.items() if key}
        letter = row["answer"].upper()
        rows.append({
            "category": row["category"],
            "topic": row["topic"],
            "question": row["question"],
            "options": [row["option_a"], row["option_b"], row["option_c"], row["option_d"]],
            "answer": "ABCD".index(letter) if len(letter) == 1 and letter in "ABCD" else -1,
        })
    return rows
