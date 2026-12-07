"""API tests. They run against a temporary SQLite file, so Docker is not needed."""

import os
import tempfile
from pathlib import Path

_tmp = Path(tempfile.mkdtemp()) / "test.db"
os.environ["DATABASE_URL"] = f"sqlite:///{_tmp.as_posix()}"

import pytest  # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402

from app.main import app  # noqa: E402


@pytest.fixture(scope="module")
def client():
    with TestClient(app) as c:  # runs startup: creates tables, loads books.csv
        yield c


def test_health(client):
    assert client.get("/health").json() == {"status": "ok"}


def test_books_seeded(client):
    page = client.get("/books", params={"limit": 5}).json()
    assert page["total"] == 10000
    assert len(page["items"]) == 5
    first = page["items"][0]
    assert first["id"] == 1
    assert first["title"].startswith("The Hunger Games")
    assert first["isbn"] == "0439023483"
    assert first["available"] is True


def test_book_search_and_sort(client):
    page = client.get("/books", params={"q": "rowling", "limit": 100}).json()
    assert page["total"] > 0
    assert all("rowling" in b["authors"].lower() or "rowling" in b["title"].lower() for b in page["items"])
    top = client.get("/books", params={"sort": "rating", "limit": 2}).json()["items"]
    assert top[0]["average_rating"] >= top[1]["average_rating"]


def test_book_not_found(client):
    assert client.get("/books/999999").status_code == 404


def test_members_crud(client):
    assert len(client.get("/members").json()) == 3  # sample members
    r = client.post("/members", json={"name": "Test Person", "email": "Test@Example.com"})
    assert r.status_code == 201
    m = r.json()
    assert m["email"] == "test@example.com"
    assert client.post("/members", json={"name": "Dup", "email": "test@example.com"}).status_code == 409
    assert client.post("/members", json={"name": "Bad", "email": "not-an-email"}).status_code == 422
    r = client.patch(f"/members/{m['id']}", json={"name": "Renamed"})
    assert r.json()["name"] == "Renamed"
    assert client.delete(f"/members/{m['id']}").status_code == 204
    assert client.get(f"/members/{m['id']}").status_code == 404


def test_loan_lifecycle(client):
    member = client.post("/members", json={"name": "Borrower", "email": "borrower@example.com"}).json()
    r = client.post("/loans", json={"book_id": 2, "member_id": member["id"], "days": 7})
    assert r.status_code == 201
    loan = r.json()
    assert loan["returned_at"] is None and loan["overdue"] is False
    assert loan["book"]["id"] == 2 and loan["member"]["id"] == member["id"]

    assert client.get("/books/2").json()["available"] is False
    assert client.post("/loans", json={"book_id": 2, "member_id": member["id"]}).status_code == 409
    assert client.get(f"/members/{member['id']}").json()["active_loans"] == 1
    assert any(l["id"] == loan["id"] for l in client.get("/loans", params={"status": "active"}).json())
    assert client.get("/books", params={"available": False}).json()["total"] == 1
    assert client.get("/stats").json()["active_loans"] == 1

    # a member with loans on record cannot be deleted
    assert client.delete(f"/members/{member['id']}").status_code == 409

    r = client.post(f"/loans/{loan['id']}/return")
    assert r.status_code == 200 and r.json()["returned_at"] is not None
    assert client.post(f"/loans/{loan['id']}/return").status_code == 409
    assert client.get("/books/2").json()["available"] is True
    assert client.get("/loans", params={"status": "returned"}).json()[0]["id"] == loan["id"]


def test_loan_errors(client):
    assert client.post("/loans", json={"book_id": 999999, "member_id": 1}).status_code == 404
    assert client.post("/loans", json={"book_id": 1, "member_id": 999999}).status_code == 404
    assert client.post("/loans", json={"book_id": 1, "member_id": 1, "days": 0}).status_code == 422


def test_openapi(client):
    paths = client.get("/openapi.json").json()["paths"]
    for p in ["/books", "/books/{book_id}", "/members", "/loans", "/loans/{loan_id}/return"]:
        assert p in paths
