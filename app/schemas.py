"""The JSON shapes the API accepts and returns (shown in /docs and /openapi.json)."""

from datetime import datetime

from pydantic import BaseModel, ConfigDict, EmailStr, Field


class BookOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    title: str
    authors: str
    original_publication_year: int | None
    isbn: str | None
    language_code: str | None
    average_rating: float | None
    ratings_count: int | None
    image_url: str | None
    small_image_url: str | None
    available: bool = Field(default=True, description="False while the book is on an active loan.")


class BookPage(BaseModel):
    items: list[BookOut]
    total: int
    limit: int
    offset: int


class MemberIn(BaseModel):
    name: str = Field(min_length=1, max_length=200)
    email: EmailStr


class MemberUpdate(BaseModel):
    name: str | None = Field(default=None, min_length=1, max_length=200)
    email: EmailStr | None = None


class MemberOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    name: str
    email: str
    joined_at: datetime
    active_loans: int = 0


class LoanIn(BaseModel):
    book_id: int
    member_id: int
    days: int = Field(default=14, ge=1, le=90, description="Loan length in days.")


class LoanBook(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    title: str
    authors: str
    small_image_url: str | None


class LoanMember(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    name: str
    email: str


class LoanOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    book_id: int
    member_id: int
    loaned_at: datetime
    due_at: datetime
    returned_at: datetime | None
    overdue: bool
    book: LoanBook
    member: LoanMember


class Stats(BaseModel):
    books: int
    members: int
    active_loans: int
    overdue_loans: int
