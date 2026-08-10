"""
Authentication (who are you?) and authorization (what may you do?).

Two ways in, one way through:

    password  ─┐
                ├──> we verify ──> we check the users table ──> our own JWT
    Google    ─┘

Whichever door someone uses, they end up holding the same token, and every
protected endpoint only ever checks that token. Adding a third door later
(SSO, API keys) changes nothing downstream.

There is no public signup. A row in `users` must already exist, created by an
admin. That is what makes it safe to match an incoming Google login to an
existing account by email — an admin already vouched for that address.
"""

import secrets
from datetime import datetime, timedelta, timezone
from typing import Annotated, Any
from pathlib import Path
import json

import bcrypt
import jwt
from fastapi import Depends, HTTPException, status
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from jwt import PyJWKClient
from jwt.exceptions import InvalidTokenError
from sqlalchemy import func, select
from sqlalchemy.orm import Session

import config
import database
from database import User

# Google API client will be lazy-loaded if Groups are enabled
_admin_service = None

class GroupsUnavailable(RuntimeError):
    """The directory could not be consulted.

    Deliberately distinct from "this user is in no groups". Group membership
    gates login, so conflating the two turns a Google outage into a silent
    lockout that looks like a permissions decision.
    """


def _get_admin_service():
    """Lazy-load the Google Admin Directory API client.

    Raises GroupsUnavailable rather than returning None, so a misconfiguration
    surfaces as an error instead of as an empty group list.
    """
    global _admin_service
    if _admin_service is not None:
        return _admin_service
    if not config.GOOGLE_SERVICE_ACCOUNT_KEY_PATH:
        raise GroupsUnavailable("GOOGLE_SERVICE_ACCOUNT_KEY_PATH is not set")
    if not config.GOOGLE_ADMIN_SUBJECT:
        raise GroupsUnavailable("GOOGLE_ADMIN_SUBJECT is not set")
    try:
        from google.oauth2 import service_account
        from googleapiclient.discovery import build

        # groups().list(userKey=...) needs group.readonly. The member.readonly
        # scope alone returns 403: it covers reading the members of a known
        # group, not listing the groups a user belongs to.
        scopes = [
            "https://www.googleapis.com/auth/admin.directory.group.readonly",
            "https://www.googleapis.com/auth/admin.directory.group.member.readonly",
        ]
        creds = service_account.Credentials.from_service_account_file(
            config.GOOGLE_SERVICE_ACCOUNT_KEY_PATH,
            scopes=scopes,
        # A service account acting as itself has no directory to read.
        # Domain-wide delegation lets it act as a real Workspace administrator;
        # without .with_subject() every call returns 403.
        ).with_subject(config.GOOGLE_ADMIN_SUBJECT)
        _admin_service = build("admin", "directory_v1", credentials=creds)
        return _admin_service
    except GroupsUnavailable:
        raise
    except Exception as exc:
        raise GroupsUnavailable(
            f"could not initialise the Admin Directory API: {exc}"
        ) from exc

# ---------------------------------------------------------------------------
# PASSWORDS
# ---------------------------------------------------------------------------
def hash_password(plain: str) -> str:
    """bcrypt is deliberately slow (~100ms) — that is the point. A fast hash
    lets an attacker with a stolen database try billions of guesses."""
    return bcrypt.hashpw(plain.encode(), bcrypt.gensalt()).decode()


def verify_password(plain: str, hashed: str) -> bool:
    return bcrypt.checkpw(plain.encode(), hashed.encode())


# A real bcrypt hash of a random string. Used to burn the same ~100ms when the
# email does not exist as when it does, so response timing cannot be used to
# discover which addresses are registered.
_DUMMY_HASH = hash_password(secrets.token_urlsafe(16))


# ---------------------------------------------------------------------------
# OUR OWN TOKENS
# ---------------------------------------------------------------------------
bearer_scheme = HTTPBearer(auto_error=False)

CREDENTIALS_EXCEPTION = HTTPException(
    status_code=status.HTTP_401_UNAUTHORIZED,
    detail="Could not validate credentials",
    headers={"WWW-Authenticate": "Bearer"},
)


def create_access_token(user: User) -> str:
    now = datetime.now(timezone.utc)
    payload = {
        "sub": str(user.id),
        "email": user.email,
        "role": user.role,
        "iat": now,
        "exp": now + timedelta(minutes=config.ACCESS_TOKEN_EXPIRE_MINUTES),
    }
    return jwt.encode(payload, config.SECRET_KEY, algorithm=config.ALGORITHM)


async def get_current_user(
    creds: Annotated[HTTPAuthorizationCredentials | None, Depends(bearer_scheme)],
    db: Annotated[Session, Depends(database.get_db)],
) -> User:
    if creds is None:
        raise CREDENTIALS_EXCEPTION
    try:
        payload = jwt.decode(
            creds.credentials, config.SECRET_KEY, algorithms=[config.ALGORITHM]
        )
    except InvalidTokenError:
        # expired, tampered, malformed, or signed with the wrong algorithm
        raise CREDENTIALS_EXCEPTION

    user = db.get(User, int(payload.get("sub", 0)))
    if user is None:
        raise CREDENTIALS_EXCEPTION
    # Checked live from the database, not from the token: disabling an account
    # must take effect immediately, not whenever their token happens to expire.
    if user.disabled:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Account disabled")
    return user


def require_role(*allowed: str):
    """Dependency factory — this is the authorization layer."""

    async def checker(user: Annotated[User, Depends(get_current_user)]) -> User:
        if user.role not in allowed:
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail=f"Requires role: {' or '.join(allowed)}",
            )
        return user

    return checker


# ---------------------------------------------------------------------------
# PASSWORD LOGIN
# ---------------------------------------------------------------------------
INVALID_LOGIN = HTTPException(
    status_code=status.HTTP_401_UNAUTHORIZED, detail="Incorrect email or password"
)


def authenticate_password(db: Session, email: str, password: str) -> User:
    """
    Deliberately vague on failure. "No such user" and "wrong password" return
    the identical message, so this endpoint cannot be used to enumerate who
    has an account here.
    """
    user = db.scalar(select(User).where(User.email == email.lower()))

    if user is None or user.password_hash is None:
        verify_password(password, _DUMMY_HASH)  # equalise timing
        raise INVALID_LOGIN

    now = datetime.now(timezone.utc)
    if user.locked_until and user.locked_until.replace(tzinfo=timezone.utc) > now:
        raise HTTPException(
            status_code=status.HTTP_429_TOO_MANY_REQUESTS,
            detail="Too many failed attempts. Try again later.",
        )

    if not verify_password(password, user.password_hash):
        user.failed_logins += 1
        if user.failed_logins >= config.MAX_FAILED_LOGINS:
            user.locked_until = now + timedelta(minutes=config.LOCKOUT_MINUTES)
            user.failed_logins = 0
        db.commit()
        raise INVALID_LOGIN

    if user.disabled:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Account disabled")

    user.failed_logins = 0
    user.locked_until = None
    user.last_login_at = now
    db.commit()
    return user


# ---------------------------------------------------------------------------
# GOOGLE LOGIN
# ---------------------------------------------------------------------------
_jwks_client = PyJWKClient(config.GOOGLE_JWKS_URI, cache_keys=True)


def verify_google_id_token(id_token: str) -> dict[str, Any]:
    """
    Never trust an ID token you have not verified. This checks:
      - the signature against Google's current public key (RS256)
      - `aud` is OUR client id, not another app's
      - `iss` really is Google
      - `exp` has not passed
    Skip any of these and "sign in with Google" becomes "sign in as anyone".
    """
    try:
        signing_key = _jwks_client.get_signing_key_from_jwt(id_token)
        claims = jwt.decode(
            id_token,
            signing_key.key,
            algorithms=["RS256"],
            audience=config.GOOGLE_CLIENT_ID,
        )
    except Exception as exc:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail=f"Invalid Google ID token: {exc}",
        )
    if claims.get("iss") not in config.GOOGLE_ISSUERS:
        raise HTTPException(status_code=401, detail="Unexpected token issuer")
    return claims


def _apply_group_role(db: Session, user: User, group_role: str) -> None:
    """Set the role from group membership, but never remove the last admin.

    PATCH /admin/users/{id} already refuses to leave the platform with no
    administrator. The login path had no equivalent guard, so a renamed or
    emptied admin group could demote everyone with no way back through the API.
    """
    if user.role == group_role:
        return
    if user.role == "admin" and group_role != "admin":
        other_admins = db.scalar(
            select(func.count())
            .select_from(User)
            .where(
                User.role == "admin",
                User.disabled.is_(False),
                User.id != user.id,
            )
        )
        if not other_admins:
            print(
                f"[Groups] Refusing to demote {user.email}: last remaining "
                f"admin. Check REQUIRED_ADMIN_GROUPS."
            )
            return
    user.role = group_role


def authenticate_google(
    db: Session, claims: dict[str, Any], *, group_role: str | None = None
) -> User:
    """
    A verified Google identity is not permission to use this platform.

    With Groups enabled the directory decides: `group_role` is the role implied
    by membership, and a row is created on first sign-in. With Groups disabled
    `group_role` is None, the users table decides, and an unprovisioned email
    is refused.
    """
    if not claims.get("email_verified"):
        raise HTTPException(status_code=403, detail="Google email is not verified")

    sub = claims["sub"]
    email = claims["email"].lower()

    # Prefer the permanent Google id. Emails can be reassigned; `sub` cannot.
    user = db.scalar(select(User).where(User.google_sub == sub))

    if user is None:
        user = db.scalar(select(User).where(User.email == email))
        if user is None:
            if group_role is None:
                raise HTTPException(
                    status_code=status.HTTP_403_FORBIDDEN,
                    detail="This account has not been provisioned. Ask an admin to add you.",
                )
            # Group membership already authorised this person, so requiring an
            # admin to hand-create the row as well would be busywork.
            user = User(email=email, role=group_role, google_sub=sub)
            db.add(user)
            db.flush()
        else:
            if user.google_sub is not None and user.google_sub != sub:
                # Same email, different Google account. Refuse rather than guess.
                raise HTTPException(
                    status_code=status.HTTP_409_CONFLICT,
                    detail="This email is already linked to a different Google account.",
                )
            user.google_sub = sub  # first Google sign-in: link it

    if user.disabled:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Account disabled")

    if group_role is not None:
        _apply_group_role(db, user, group_role)

    # Refresh profile details. The role is set above from group membership when
    # Groups is enabled, and left alone entirely when it is not.
    user.name = claims.get("name") or user.name
    user.picture = claims.get("picture") or user.picture
    user.last_login_at = datetime.now(timezone.utc)
    db.commit()
    return user


def enforce_workspace_domain(claims: dict[str, Any]) -> None:
    """Refuse sign-ins from outside the Workspace domain.

    `hd` is the hosted-domain claim Google puts on tokens issued to Workspace
    accounts; personal accounts have none. Checked before any Admin API call
    because it costs nothing, needs no service account, and means a directory
    outage can only ever narrow access, never widen it.
    """
    if not config.GOOGLE_WORKSPACE_DOMAIN:
        return
    if (claims.get("hd") or "").lower() != config.GOOGLE_WORKSPACE_DOMAIN:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail=f"Sign in with your {config.GOOGLE_WORKSPACE_DOMAIN} account.",
        )


def fetch_user_groups(email: str) -> list[str]:
    """Group addresses this user belongs to, lowercased.

    Raises GroupsUnavailable if the directory cannot be reached. It must never
    return [] to mean "the lookup failed" — under the group-gated design that
    is indistinguishable from "authorised for nothing".
    """
    if not config.GOOGLE_GROUPS_ENABLED:
        return []

    admin_service = _get_admin_service()
    try:
        results = admin_service.groups().list(userKey=email, maxResults=200).execute()
    except Exception as exc:
        raise GroupsUnavailable(f"group lookup failed for {email}: {exc}") from exc
    return [g["email"].lower() for g in results.get("groups", []) if g.get("email")]


def assign_role_from_groups(email: str, groups: list[str]) -> str | None:
    """The role implied by group membership, or None if nothing matches.

    None means "not authorised" and must be treated as a refusal. Returning a
    default role here is what previously demoted hand-set admins to viewer.

    BOOTSTRAP_ADMIN_EMAIL is always admin regardless of membership: it is the
    break-glass account, and without it one mistyped group name locks out
    everybody, including the only person who could correct the group names.
    """
    if config.BOOTSTRAP_ADMIN_EMAIL and email.lower() == config.BOOTSTRAP_ADMIN_EMAIL:
        return "admin"

    groups_lower = {g.lower() for g in groups}

    for admin_group in config.REQUIRED_ADMIN_GROUPS:
        if admin_group in groups_lower:
            return "admin"

    for viewer_group in config.REQUIRED_VIEWER_GROUPS:
        if viewer_group in groups_lower:
            return "viewer"

    return None
