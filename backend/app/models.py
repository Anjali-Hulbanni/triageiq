"""Database tables (SQLite via SQLModel)."""
from typing import Optional

from sqlmodel import Field, SQLModel, create_engine, Session

import os

from pathlib import Path

_DEFAULT_DB = Path(__file__).resolve().parent.parent / "triageiq.db"
DB_URL = os.environ.get("TRIAGEIQ_DB", f"sqlite:///{_DEFAULT_DB.as_posix()}")
engine = create_engine(DB_URL, connect_args={"check_same_thread": False})


class Ticket(SQLModel, table=True):
    id: Optional[int] = Field(default=None, primary_key=True)
    category: str
    confidence: float
    reasons: str = "[]"            # JSON list of classification reasons
    urgency: str
    urgency_reasons: str = "[]"    # JSON list
    sentiment: str = "neutral"
    sentiment_score: float = 0.0
    customer_name: str = ""
    customer_email: str = ""
    order_id: Optional[str] = None
    account_id: Optional[str] = None
    subject: str = ""
    summary: str = ""
    requested_action: str = ""
    status: str = "new"            # new | draft_ready | ticket_created | resolved
    sla_start: float = 0.0         # epoch seconds (simulated clock)
    sla_due: Optional[float] = None
    escalation_level: int = 0      # 0 none, 1 at-risk escalation, 2 breach escalation
    draft_reply: str = ""
    guardrail_flags: str = "[]"
    email_count: int = 1
    duplicate_count: int = 0
    created_at: float = 0.0
    updated_at: float = 0.0
    resolved_at: Optional[float] = None


class Email(SQLModel, table=True):
    id: Optional[int] = Field(default=None, primary_key=True)
    ticket_id: int = Field(index=True, foreign_key="ticket.id")
    ext_id: str = ""
    from_name: str = ""
    from_email: str = ""
    subject: str = ""
    body: str = ""
    received_at: float = 0.0
    kind: str = "original"         # original | follow_up | duplicate
    merge_reason: str = ""
    predicted_category: str = ""
    predicted_urgency: str = ""
    order_id: Optional[str] = None


class Event(SQLModel, table=True):
    id: Optional[int] = Field(default=None, primary_key=True)
    ticket_id: int = Field(index=True)
    ts: float
    kind: str                      # created | merged | duplicate | escalated | breached | status | draft
    message: str


class Setting(SQLModel, table=True):
    key: str = Field(primary_key=True)
    value: str                     # JSON


def init_db():
    SQLModel.metadata.create_all(engine)


def get_session():
    with Session(engine) as session:
        yield session
