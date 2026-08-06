import os
os.environ.setdefault("SECRET_KEY", "test-secret-key-with-at-least-32-bytes")
os.environ.setdefault("GOOGLE_CLIENT_ID", "test-google-client-id.apps.googleusercontent.com")
os.environ.setdefault("DATABASE_URL", "sqlite:///./test_artemis.db")
os.environ.setdefault("BOOTSTRAP_ADMIN_EMAIL", "")

import pytest
from fastapi.testclient import TestClient

import auth
import database
from database import Base, User
from main import app


@pytest.fixture(autouse=True)
def reset_database():
    Base.metadata.drop_all(bind=database.engine)
    Base.metadata.create_all(bind=database.engine)
    yield
    Base.metadata.drop_all(bind=database.engine)


@pytest.fixture
def client():
    with TestClient(app) as test_client:
        yield test_client


@pytest.fixture
def db_session():
    db = database.SessionLocal()
    try:
        yield db
    finally:
        db.close()


@pytest.fixture
def create_user(db_session):
    def _create_user(
        *,
        email: str = "viewer@example.com",
        password: str | None = "correct-password",
        role: str = "viewer",
        disabled: bool = False,
        google_sub: str | None = None,
    ):
        user = User(
            email=email.lower(),
            role=role,
            disabled=disabled,
            password_hash=auth.hash_password(password) if password else None,
            google_sub=google_sub,
        )
        db_session.add(user)
        db_session.commit()
        db_session.refresh(user)
        return user

    return _create_user
