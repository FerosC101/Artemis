"""
The database: SQLite via SQLAlchemy.

One file on disk (artemis.db). Survives restarts. Swapping to Postgres later
means changing DATABASE_URL and nothing else, which is the main reason to use
SQLAlchemy rather than raw sqlite3.
"""

from datetime import datetime, timezone

from sqlalchemy import (
    Boolean,
    DateTime,
    Float,
    ForeignKey,
    Integer,
    String,
    create_engine,
)
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column, relationship, sessionmaker

import config

# check_same_thread=False is required for SQLite + FastAPI, because requests
# are handled on different threads than the one that opened the connection.
engine = create_engine(
    config.DATABASE_URL,
    connect_args={"check_same_thread": False} if config.DATABASE_URL.startswith("sqlite") else {},
)
SessionLocal = sessionmaker(bind=engine, autoflush=False, autocommit=False)


class Base(DeclarativeBase):
    pass


def utcnow() -> datetime:
    return datetime.now(timezone.utc)


class User(Base):
    """
    One row per person. Created by an admin — there is no public signup.

    A user may have a password, a linked Google account, or both. Because the
    row is created by an admin who vouched for the email, matching an incoming
    Google login to it by email is safe. That is the whole reason provisioning
    exists here.
    """

    __tablename__ = "users"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    email: Mapped[str] = mapped_column(String(320), unique=True, index=True)
    name: Mapped[str | None] = mapped_column(String(200), default=None)
    picture: Mapped[str | None] = mapped_column(String(500), default=None)
    role: Mapped[str] = mapped_column(String(20), default="viewer")  # viewer | admin
    disabled: Mapped[bool] = mapped_column(Boolean, default=False)

    # Password login. NULL means this user has no password and must use Google.
    password_hash: Mapped[str | None] = mapped_column(String(200), default=None)
    must_change_password: Mapped[bool] = mapped_column(Boolean, default=False)

    # Google login. NULL until their first Google sign-in.
    # `sub` is Google's permanent id for the account — unlike an email, it
    # never changes, so we store it once linked and match on it thereafter.
    google_sub: Mapped[str | None] = mapped_column(String(64), unique=True, default=None)

    # Google Groups membership. Stored as comma-separated emails for easy querying.
    # Updated on each Google sign-in.
    groups: Mapped[str | None] = mapped_column(String(2000), default=None)

    # Brute-force protection
    failed_logins: Mapped[int] = mapped_column(Integer, default=0)
    locked_until: Mapped[datetime | None] = mapped_column(DateTime, default=None)

    created_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow)
    last_login_at: Mapped[datetime | None] = mapped_column(DateTime, default=None)


class MonitoredModel(Base):
    """An ML model whose health we track."""

    __tablename__ = "models"

    model_id: Mapped[str] = mapped_column(String(100), primary_key=True)
    name: Mapped[str] = mapped_column(String(200))
    status: Mapped[str] = mapped_column(String(20), default="healthy")
    accuracy: Mapped[float] = mapped_column(Float, default=0.0)
    drift_score: Mapped[float] = mapped_column(Float, default=0.0)
    latency_p95_ms: Mapped[float] = mapped_column(Float, default=0.0)
    last_checked: Mapped[datetime] = mapped_column(DateTime, default=utcnow)

    readings: Mapped[list["MetricReading"]] = relationship(
        back_populates="model", cascade="all, delete-orphan"
    )


class MetricReading(Base):
    """
    Append-only history. The current values live on MonitoredModel; this table
    keeps every submission so the frontend can draw trend lines later.
    """

    __tablename__ = "metric_readings"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    model_id: Mapped[str] = mapped_column(ForeignKey("models.model_id"), index=True)
    accuracy: Mapped[float] = mapped_column(Float)
    drift_score: Mapped[float] = mapped_column(Float)
    latency_p95_ms: Mapped[float] = mapped_column(Float)
    status: Mapped[str] = mapped_column(String(20))
    recorded_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow, index=True)
    submitted_by: Mapped[int | None] = mapped_column(ForeignKey("users.id"), default=None)

    model: Mapped[MonitoredModel] = relationship(back_populates="readings")


def get_db():
    """FastAPI dependency: one session per request, always closed."""
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()


def create_tables() -> None:
    Base.metadata.create_all(bind=engine)
