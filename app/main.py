"""Library API: books, members and loans.

Interactive docs:  http://localhost:8000/docs
Machine-readable:  http://localhost:8000/openapi.json
"""

import os
from contextlib import asynccontextmanager
from datetime import datetime, timedelta, timezone

from fastapi import Depends, FastAPI, HTTPException, Query, Response, status
from fastapi.middleware.cors import CORSMiddleware
from sqlalchemy import func, or_, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session, selectinload

from . import schemas
from .database import Base, SessionLocal, engine, get_db
from .models import Book, Loan, Member
from .seed import seed


@asynccontextmanager
async def lifespan(app: FastAPI):
    Base.metadata.create_all(engine)
    with SessionLocal() as db:
        seed(db)
    yield


app = FastAPI(
    title="Library API",
    version="1.0.0",
    description="Books (from goodbooks-10k books.csv), members, and loans.",
    lifespan=lifespan,
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=os.getenv(
        "CORS_ORIGINS", "http://localhost:5173,http://127.0.0.1:5173"
    ).split(","),
    allow_methods=["*"],
    allow_headers=["*"],
)


def now() -> datetime:
    return datetime.now(timezone.utc)


def as_utc(dt: datetime) -> datetime:
    # SQLite gives back naive datetimes; PostgreSQL gives aware ones.
    return dt if dt.tzinfo else dt.replace(tzinfo=timezone.utc)


def active_loan_book_ids(db: Session, book_ids: list[int]) -> set[int]:
    if not book_ids:
        return set()
    rows = db.scalars(
        select(Loan.book_id).where(Loan.book_id.in_(book_ids), Loan.returned_at.is_(None))
    )
    return set(rows)


def book_out(book: Book, on_loan: set[int]) -> schemas.BookOut:
    return schemas.BookOut.model_validate(book, from_attributes=True).model_copy(
        update={"available": book.id not in on_loan}
    )


def loan_out(loan: Loan) -> schemas.LoanOut:
    overdue = loan.returned_at is None and as_utc(loan.due_at) < now()
    data = schemas.LoanOut.model_validate(
        {
            "id": loan.id,
            "book_id": loan.book_id,
            "member_id": loan.member_id,
            "loaned_at": as_utc(loan.loaned_at),
            "due_at": as_utc(loan.due_at),
            "returned_at": as_utc(loan.returned_at) if loan.returned_at else None,
            "overdue": overdue,
            "book": schemas.LoanBook.model_validate(loan.book),
            "member": schemas.LoanMember.model_validate(loan.member),
        }
    )
    return data


# ---------- health & stats ----------


@app.get("/health", tags=["meta"])
def health():
    return {"status": "ok"}


@app.get("/stats", response_model=schemas.Stats, tags=["meta"])
def stats(db: Session = Depends(get_db)):
    active = select(func.count()).select_from(Loan).where(Loan.returned_at.is_(None))
    return schemas.Stats(
        books=db.scalar(select(func.count()).select_from(Book)),
        members=db.scalar(select(func.count()).select_from(Member)),
        active_loans=db.scalar(active),
        overdue_loans=db.scalar(active.where(Loan.due_at < now())),
    )


# ---------- books ----------


@app.get("/books", response_model=schemas.BookPage, tags=["books"])
def list_books(
    q: str | None = Query(None, description="Search in title and authors."),
    available: bool | None = Query(None, description="Only books that are (or are not) on loan."),
    sort: str = Query("id", pattern="^(id|title|authors|year|rating|popularity)$"),
    limit: int = Query(20, ge=1, le=100),
    offset: int = Query(0, ge=0),
    db: Session = Depends(get_db),
):
    stmt = select(Book)
    if q:
        like = f"%{q.strip()}%"
        stmt = stmt.where(or_(Book.title.ilike(like), Book.authors.ilike(like)))
    on_loan_subq = select(Loan.book_id).where(Loan.returned_at.is_(None))
    if available is True:
        stmt = stmt.where(Book.id.not_in(on_loan_subq))
    elif available is False:
        stmt = stmt.where(Book.id.in_(on_loan_subq))

    total = db.scalar(select(func.count()).select_from(stmt.subquery()))
    order = {
        "id": Book.id,
        "title": Book.title,
        "authors": Book.authors,
        "year": Book.original_publication_year.desc(),
        "rating": Book.average_rating.desc(),
        "popularity": Book.ratings_count.desc(),
    }[sort]
    books = db.scalars(stmt.order_by(order, Book.id).limit(limit).offset(offset)).all()
    on_loan = active_loan_book_ids(db, [b.id for b in books])
    return schemas.BookPage(
        items=[book_out(b, on_loan) for b in books], total=total, limit=limit, offset=offset
    )


@app.get("/books/{book_id}", response_model=schemas.BookOut, tags=["books"])
def get_book(book_id: int, db: Session = Depends(get_db)):
    book = db.get(Book, book_id)
    if not book:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Book not found")
    return book_out(book, active_loan_book_ids(db, [book_id]))


# ---------- members ----------


def member_out(db: Session, member: Member) -> schemas.MemberOut:
    count = db.scalar(
        select(func.count())
        .select_from(Loan)
        .where(Loan.member_id == member.id, Loan.returned_at.is_(None))
    )
    out = schemas.MemberOut.model_validate(member)
    return out.model_copy(update={"active_loans": count, "joined_at": as_utc(member.joined_at)})


@app.get("/members", response_model=list[schemas.MemberOut], tags=["members"])
def list_members(
    q: str | None = Query(None, description="Search in name and email."),
    db: Session = Depends(get_db),
):
    stmt = select(Member).order_by(Member.name, Member.id)
    if q:
        like = f"%{q.strip()}%"
        stmt = stmt.where(or_(Member.name.ilike(like), Member.email.ilike(like)))
    return [member_out(db, m) for m in db.scalars(stmt)]


@app.post(
    "/members",
    response_model=schemas.MemberOut,
    status_code=status.HTTP_201_CREATED,
    tags=["members"],
)
def create_member(body: schemas.MemberIn, db: Session = Depends(get_db)):
    member = Member(name=body.name.strip(), email=body.email.lower())
    db.add(member)
    try:
        db.commit()
    except IntegrityError:
        db.rollback()
        raise HTTPException(status.HTTP_409_CONFLICT, "A member with that email already exists")
    db.refresh(member)
    return member_out(db, member)


@app.get("/members/{member_id}", response_model=schemas.MemberOut, tags=["members"])
def get_member(member_id: int, db: Session = Depends(get_db)):
    member = db.get(Member, member_id)
    if not member:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Member not found")
    return member_out(db, member)


@app.patch("/members/{member_id}", response_model=schemas.MemberOut, tags=["members"])
def update_member(member_id: int, body: schemas.MemberUpdate, db: Session = Depends(get_db)):
    member = db.get(Member, member_id)
    if not member:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Member not found")
    if body.name is not None:
        member.name = body.name.strip()
    if body.email is not None:
        member.email = body.email.lower()
    try:
        db.commit()
    except IntegrityError:
        db.rollback()
        raise HTTPException(status.HTTP_409_CONFLICT, "A member with that email already exists")
    return member_out(db, member)


@app.delete("/members/{member_id}", status_code=status.HTTP_204_NO_CONTENT, tags=["members"])
def delete_member(member_id: int, db: Session = Depends(get_db)):
    member = db.get(Member, member_id)
    if not member:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Member not found")
    if db.scalar(select(func.count()).select_from(Loan).where(Loan.member_id == member_id)):
        raise HTTPException(
            status.HTTP_409_CONFLICT, "This member has loans on record and cannot be deleted"
        )
    db.delete(member)
    db.commit()
    return Response(status_code=status.HTTP_204_NO_CONTENT)


# ---------- loans ----------


def load_loan(db: Session, loan_id: int) -> Loan | None:
    return db.scalar(
        select(Loan)
        .where(Loan.id == loan_id)
        .options(selectinload(Loan.book), selectinload(Loan.member))
    )


@app.get("/loans", response_model=list[schemas.LoanOut], tags=["loans"])
def list_loans(
    status_: str = Query(
        "all", alias="status", pattern="^(all|active|returned|overdue)$"
    ),
    member_id: int | None = None,
    book_id: int | None = None,
    db: Session = Depends(get_db),
):
    stmt = (
        select(Loan)
        .options(selectinload(Loan.book), selectinload(Loan.member))
        .order_by(Loan.loaned_at.desc(), Loan.id.desc())
    )
    if status_ == "active":
        stmt = stmt.where(Loan.returned_at.is_(None))
    elif status_ == "returned":
        stmt = stmt.where(Loan.returned_at.is_not(None))
    elif status_ == "overdue":
        stmt = stmt.where(Loan.returned_at.is_(None), Loan.due_at < now())
    if member_id is not None:
        stmt = stmt.where(Loan.member_id == member_id)
    if book_id is not None:
        stmt = stmt.where(Loan.book_id == book_id)
    return [loan_out(l) for l in db.scalars(stmt)]


@app.post(
    "/loans",
    response_model=schemas.LoanOut,
    status_code=status.HTTP_201_CREATED,
    tags=["loans"],
)
def create_loan(body: schemas.LoanIn, db: Session = Depends(get_db)):
    if not db.get(Book, body.book_id):
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Book not found")
    if not db.get(Member, body.member_id):
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Member not found")
    if active_loan_book_ids(db, [body.book_id]):
        raise HTTPException(status.HTTP_409_CONFLICT, "This book is already on loan")
    start = now()
    loan = Loan(
        book_id=body.book_id,
        member_id=body.member_id,
        loaned_at=start,
        due_at=start + timedelta(days=body.days),
    )
    db.add(loan)
    db.commit()
    return loan_out(load_loan(db, loan.id))


@app.get("/loans/{loan_id}", response_model=schemas.LoanOut, tags=["loans"])
def get_loan(loan_id: int, db: Session = Depends(get_db)):
    loan = load_loan(db, loan_id)
    if not loan:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Loan not found")
    return loan_out(loan)


@app.post("/loans/{loan_id}/return", response_model=schemas.LoanOut, tags=["loans"])
def return_loan(loan_id: int, db: Session = Depends(get_db)):
    loan = load_loan(db, loan_id)
    if not loan:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Loan not found")
    if loan.returned_at is not None:
        raise HTTPException(status.HTTP_409_CONFLICT, "This loan was already returned")
    loan.returned_at = now()
    db.commit()
    return loan_out(loan)
