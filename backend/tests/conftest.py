import os

# These are forced, not setdefault.
#
# The reset_database fixture below calls drop_all(). With setdefault, an
# inherited DATABASE_URL wins — so running pytest anywhere that already has one
# set (inside the running container, or in a shell that sourced .env) points
# the test suite at a real database and destroys it. That is not hypothetical;
# it happened.
#
# BOOTSTRAP_ADMIN_EMAIL is forced empty for a subtler reason: an inherited
# value makes bootstrap() create an extra admin, which silently changes the
# meaning of any test that counts administrators.
#
# The Groups settings are forced off so a populated .env cannot switch the
# suite onto a different code path than the one it means to test.
os.environ["DATABASE_URL"] = "sqlite:///./test_artemis.db"
os.environ["BOOTSTRAP_ADMIN_EMAIL"] = ""
os.environ["GOOGLE_GROUPS_ENABLED"] = "false"
os.environ["GOOGLE_WORKSPACE_DOMAIN"] = ""
os.environ["REQUIRED_ADMIN_GROUPS"] = ""
os.environ["REQUIRED_VIEWER_GROUPS"] = ""

# Secrets stay as setdefault: a real value here is harmless, and CI sets them.
os.environ.setdefault("SECRET_KEY", "test-secret-key-with-at-least-32-bytes")
os.environ.setdefault("GOOGLE_CLIENT_ID", "test-google-client-id.apps.googleusercontent.com")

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
