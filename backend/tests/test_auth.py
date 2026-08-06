from datetime import datetime, timedelta, timezone

import jwt

import config
from database import User


def test_password_login_returns_bearer_token_and_current_user(client, create_user):
    user = create_user(email="viewer@example.com", password="correct-password")

    response = client.post(
        "/auth/login",
        json={"email": "viewer@example.com", "password": "correct-password"},
    )

    assert response.status_code == 200
    body = response.json()
    assert body["token_type"] == "bearer"
    assert body["must_change_password"] is False

    payload = jwt.decode(
        body["access_token"],
        config.SECRET_KEY,
        algorithms=[config.ALGORITHM],
    )
    assert payload["sub"] == str(user.id)
    assert payload["email"] == "viewer@example.com"
    assert payload["role"] == "viewer"

    me = client.get("/auth/me", headers={"Authorization": f"Bearer {body['access_token']}"})
    assert me.status_code == 200
    assert me.json()["email"] == "viewer@example.com"


def test_password_login_rejects_unknown_email_with_generic_message(client):
    response = client.post(
        "/auth/login",
        json={"email": "missing@example.com", "password": "wrong-password"},
    )

    assert response.status_code == 401
    assert response.json()["detail"] == "Incorrect email or password"


def test_password_login_rejects_wrong_password_with_generic_message(client, create_user):
    create_user(email="viewer@example.com", password="correct-password")

    response = client.post(
        "/auth/login",
        json={"email": "viewer@example.com", "password": "wrong-password"},
    )

    assert response.status_code == 401
    assert response.json()["detail"] == "Incorrect email or password"


def test_password_login_rejects_disabled_user(client, create_user):
    create_user(
        email="disabled@example.com",
        password="correct-password",
        disabled=True,
    )

    response = client.post(
        "/auth/login",
        json={"email": "disabled@example.com", "password": "correct-password"},
    )

    assert response.status_code == 403
    assert response.json()["detail"] == "Account disabled"


def test_password_login_rejects_locked_user(client, db_session, create_user):
    user = create_user(email="locked@example.com", password="correct-password")
    user.locked_until = datetime.now(timezone.utc) + timedelta(minutes=5)
    db_session.commit()

    response = client.post(
        "/auth/login",
        json={"email": "locked@example.com", "password": "correct-password"},
    )

    assert response.status_code == 429
    assert response.json()["detail"] == "Too many failed attempts. Try again later."


def test_google_login_links_existing_provisioned_user(client, db_session, create_user, monkeypatch):
    create_user(email="viewer@example.com", password=None)
    monkeypatch.setattr(
        "auth.verify_google_id_token",
        lambda _: {
            "sub": "google-sub-123",
            "email": "viewer@example.com",
            "email_verified": True,
            "name": "Viewer User",
            "picture": "https://example.com/avatar.png",
        },
    )

    response = client.post(
        "/auth/google/id-token",
        json={"credential": "verified-by-test"},
    )

    assert response.status_code == 200
    saved = db_session.query(User).filter_by(email="viewer@example.com").one()
    assert saved.google_sub == "google-sub-123"
    assert saved.name == "Viewer User"


def test_google_login_rejects_unprovisioned_email(client, monkeypatch):
    monkeypatch.setattr(
        "auth.verify_google_id_token",
        lambda _: {
            "sub": "google-sub-123",
            "email": "stranger@example.com",
            "email_verified": True,
        },
    )

    response = client.post(
        "/auth/google/id-token",
        json={"credential": "verified-by-test"},
    )

    assert response.status_code == 403
    assert response.json()["detail"] == "This account has not been provisioned. Ask an admin to add you."


def test_swagger_alias_redirects_to_fastapi_docs(client):
    response = client.get("/swagger", follow_redirects=False)

    assert response.status_code == 307
    assert response.headers["location"] == "/docs"
