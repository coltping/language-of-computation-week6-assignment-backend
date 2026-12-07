"""Load data/books.csv into the books table the first time the API starts.

Also adds a few sample members, so the frontend has someone to lend books to.
Nothing is loaded if the books table already has rows.
"""

import csv
from pathlib import Path

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from .models import Book, Member

CSV_PATH = Path(__file__).resolve().parent.parent / "data" / "books.csv"

SAMPLE_MEMBERS = [
    ("Ada Lovelace", "ada@example.com"),
    ("Alan Turing", "alan@example.com"),
    ("Grace Hopper", "grace@example.com"),
]


def _int(value: str) -> int | None:
    try:
        return int(float(value))
    except (TypeError, ValueError):
        return None


def _float(value: str) -> float | None:
    try:
        return float(value)
    except (TypeError, ValueError):
        return None


def _isbn(value: str) -> str | None:
    # The CSV drops leading zeros from ISBN-10s (e.g. 439023483), so pad them back.
    value = (value or "").strip()
    if not value:
        return None
    return value.zfill(10) if value[:-1].isdigit() else value


def _text(value: str) -> str | None:
    value = (value or "").strip()
    return value or None


def seed(db: Session, csv_path: Path = CSV_PATH) -> int:
    if db.scalar(select(func.count()).select_from(Book)):
        return 0

    books = []
    with open(csv_path, newline="", encoding="utf-8") as f:
        for row in csv.DictReader(f):
            book_id = _int(row.get("book_id"))
            title = _text(row.get("title"))
            authors = _text(row.get("authors"))
            if book_id is None or not title or not authors:
                continue
            books.append(
                Book(
                    id=book_id,
                    title=title[:500],
                    authors=authors[:500],
                    original_publication_year=_int(row.get("original_publication_year")),
                    isbn=_isbn(row.get("isbn")),
                    language_code=_text(row.get("language_code")),
                    average_rating=_float(row.get("average_rating")),
                    ratings_count=_int(row.get("ratings_count")),
                    image_url=_text(row.get("image_url")),
                    small_image_url=_text(row.get("small_image_url")),
                )
            )
    db.add_all(books)

    if not db.scalar(select(func.count()).select_from(Member)):
        db.add_all(Member(name=n, email=e) for n, e in SAMPLE_MEMBERS)

    db.commit()
    return len(books)
