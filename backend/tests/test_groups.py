"""Group-gated login.

Group membership decides both whether you can sign in and what role you get
(GROUPS_DESIGN.md). Nothing here talks to Google: the ID token verification and
the directory lookup are both replaced, so these cover the decision logic only.
The integration with the real Admin Directory API is untested — there is no
Workspace domain available to this project yet.
"""

import pytest

import auth
import config
from database import User

ADMIN_GROUP = "artemis-admins@gcash.com"
VIEWER_GROUP = "artemis-viewers@gcash.com"


@pytest.fixture
def groups_enabled(monkeypatch):
    """Turn on the group-gated path with a known group configuration."""
    monkeypatch.setattr(config, "GOOGLE_GROUPS_ENABLED", True)
    monkeypatch.setattr(config, "GOOGLE_WORKSPACE_DOMAIN", "gcash.com")
    monkeypatch.setattr(config, "REQUIRED_ADMIN_GROUPS", [ADMIN_GROUP])
    monkeypatch.setattr(config, "REQUIRED_VIEWER_GROUPS", [VIEWER_GROUP])
    monkeypatch.setattr(config, "BOOTSTRAP_ADMIN_EMAIL", "")


@pytest.fixture
def google_identity(monkeypatch):
    """Return a verified Google identity with the given claims."""

    def _set(email, *, hd="gcash.com", sub="google-sub-1", name="Test User"):
        claims = {
            "sub": sub,
            "email": email,
            "email_verified": True,
            "name": name,
        }
        if hd is not None:
            claims["hd"] = hd
        monkeypatch.setattr("auth.verify_google_id_token", lambda _: claims)
        return claims

    return _set


@pytest.fixture
def directory(monkeypatch):
    """Replace the Admin Directory lookup with a fixed answer or an error."""

    def _set(groups=None, *, unavailable=False):
        def fake(email):
            if unavailable:
                raise auth.GroupsUnavailable("simulated outage")
            return list(groups or [])

        monkeypatch.setattr("auth.fetch_user_groups", fake)

    return _set


def login(client, credential="verified-by-test"):
    return client.post("/auth/google/id-token", json={"credential": credential})


# --- access ---------------------------------------------------------------


def test_member_of_admin_group_is_provisioned_as_admin(
    client, db_session, groups_enabled, google_identity, directory
):
    """First sign-in creates the row. No admin has to pre-create it."""
    google_identity("newjoiner@gcash.com")
    directory([ADMIN_GROUP])

    assert login(client).status_code == 200

    saved = db_session.query(User).filter_by(email="newjoiner@gcash.com").one()
    assert saved.role == "admin"
    assert saved.groups == ADMIN_GROUP


def test_member_of_viewer_group_is_provisioned_as_viewer(
    client, db_session, groups_enabled, google_identity, directory
):
    google_identity("viewer@gcash.com")
    directory([VIEWER_GROUP])

    assert login(client).status_code == 200
    assert db_session.query(User).filter_by(email="viewer@gcash.com").one().role == "viewer"


def test_admin_group_wins_when_in_both(
    client, db_session, groups_enabled, google_identity, directory
):
    google_identity("both@gcash.com")
    directory([VIEWER_GROUP, ADMIN_GROUP])

    assert login(client).status_code == 200
    assert db_session.query(User).filter_by(email="both@gcash.com").one().role == "admin"


def test_no_matching_group_is_refused_not_downgraded(
    client, db_session, groups_enabled, google_identity, directory
):
    """The bug this design exists to prevent.

    Membership of no relevant group must mean "not allowed in", never a quiet
    demotion to viewer.
    """
    google_identity("stranger@gcash.com")
    directory(["some-unrelated-list@gcash.com"])

    response = login(client)

    assert response.status_code == 403
    assert "not in a group" in response.json()["detail"]
    assert db_session.query(User).filter_by(email="stranger@gcash.com").first() is None


def test_no_groups_at_all_is_refused(
    client, groups_enabled, google_identity, directory
):
    google_identity("nobody@gcash.com")
    directory([])

    assert login(client).status_code == 403


# --- the domain gate ------------------------------------------------------


def test_outside_domain_is_refused_before_the_directory_is_consulted(
    client, groups_enabled, google_identity, monkeypatch
):
    """A personal account must not even reach the Admin API."""
    called = []

    def must_not_run(email):
        called.append(email)
        return [ADMIN_GROUP]

    monkeypatch.setattr("auth.fetch_user_groups", must_not_run)
    google_identity("someone@gmail.com", hd=None)  # personal: no hd claim

    response = login(client)

    assert response.status_code == 403
    assert "gcash.com" in response.json()["detail"]
    assert called == [], "the directory was consulted for an out-of-domain account"


def test_wrong_workspace_domain_is_refused(
    client, groups_enabled, google_identity, directory
):
    directory([ADMIN_GROUP])
    google_identity("someone@othercorp.com", hd="othercorp.com")

    assert login(client).status_code == 403


# --- failure handling -----------------------------------------------------


def test_directory_outage_returns_503_not_a_denial(
    client, groups_enabled, google_identity, directory
):
    """An outage must not look like a permissions decision."""
    google_identity("viewer@gcash.com")
    directory(unavailable=True)

    response = login(client)

    assert response.status_code == 503
    assert "try again" in response.json()["detail"].lower()


def test_bootstrap_admin_gets_in_even_with_no_groups(
    client, db_session, groups_enabled, google_identity, directory, monkeypatch
):
    """Break-glass: one mistyped group name must not lock out everyone."""
    monkeypatch.setattr(config, "BOOTSTRAP_ADMIN_EMAIL", "founder@gcash.com")
    google_identity("founder@gcash.com")
    directory([])

    assert login(client).status_code == 200
    assert db_session.query(User).filter_by(email="founder@gcash.com").one().role == "admin"


# --- the last-admin guard -------------------------------------------------


def test_last_admin_is_not_demoted_by_group_membership(
    client, db_session, groups_enabled, google_identity, directory, create_user
):
    """A renamed or emptied admin group must not strand the platform.

    Without this guard there is no admin left, no public signup, and no way
    back through the API.
    """
    admin = create_user(email="admin@gcash.com", password=None, role="admin")
    google_identity("admin@gcash.com")
    directory([VIEWER_GROUP])  # dropped out of the admin group

    assert login(client).status_code == 200

    db_session.refresh(admin)
    assert admin.role == "admin", "the last admin was demoted"


def test_admin_is_demoted_when_another_admin_remains(
    client, db_session, groups_enabled, google_identity, directory, create_user
):
    """The guard protects the platform, not any individual's role."""
    demoted = create_user(email="admin1@gcash.com", password=None, role="admin")
    create_user(email="admin2@gcash.com", password=None, role="admin")
    google_identity("admin1@gcash.com")
    directory([VIEWER_GROUP])

    assert login(client).status_code == 200

    db_session.refresh(demoted)
    assert demoted.role == "viewer"


def test_disabled_account_is_refused_even_with_a_valid_group(
    client, groups_enabled, google_identity, directory, create_user
):
    create_user(email="gone@gcash.com", password=None, disabled=True)
    google_identity("gone@gcash.com")
    directory([ADMIN_GROUP])

    response = login(client)

    assert response.status_code == 403
    assert response.json()["detail"] == "Account disabled"
