"""
All configuration, read from environment variables.

Nothing secret is hardcoded. Copy .env.example to .env and fill it in.
.env is gitignored and must stay that way.
"""

import os


def _require(name: str) -> str:
    """Fail at startup, not mysteriously at 3am during a request."""
    value = os.getenv(name)
    if not value:
        raise RuntimeError(
            f"Missing required environment variable: {name}. "
            "Copy .env.example to .env and fill it in."
        )
    return value


# --- Our own token signing -------------------------------------------------
SECRET_KEY = _require("SECRET_KEY")  # openssl rand -hex 32
ALGORITHM = "HS256"
ACCESS_TOKEN_EXPIRE_MINUTES = int(os.getenv("ACCESS_TOKEN_EXPIRE_MINUTES", "60"))

# --- Database --------------------------------------------------------------
DATABASE_URL = os.getenv("DATABASE_URL", "sqlite:///./artemis.db")

# --- Google ----------------------------------------------------------------
GOOGLE_CLIENT_ID = _require("GOOGLE_CLIENT_ID")
GOOGLE_JWKS_URI = "https://www.googleapis.com/oauth2/v3/certs"
GOOGLE_ISSUERS = {"https://accounts.google.com", "accounts.google.com"}
# No client secret needed: we use the popup flow, where the browser gets the
# ID token from Google directly and we only verify it. If you later add the
# redirect flow, you will need GOOGLE_CLIENT_SECRET and a redirect URI here.

# --- Google Groups ---------------------------------------------------------
GOOGLE_GROUPS_ENABLED = os.getenv("GOOGLE_GROUPS_ENABLED", "false").lower() == "true"
GOOGLE_SERVICE_ACCOUNT_KEY_PATH = os.getenv("GOOGLE_SERVICE_ACCOUNT_KEY_PATH", "")

# The Workspace domain every Google sign-in must belong to, checked against the
# ID token's `hd` claim before any Admin API call is made. Personal accounts
# carry no `hd` claim at all, so setting this excludes them without having to
# name them. Blank disables the check.
GOOGLE_WORKSPACE_DOMAIN = os.getenv("GOOGLE_WORKSPACE_DOMAIN", "").strip().lower()

# The Workspace user the service account impersonates. Domain-wide delegation
# authorises the service account to act as a real administrator; the Admin
# Directory API rejects a service account acting as itself.
GOOGLE_ADMIN_SUBJECT = os.getenv("GOOGLE_ADMIN_SUBJECT", "").strip().lower()
REQUIRED_ADMIN_GROUPS = [
    g.strip().lower()
    for g in os.getenv("REQUIRED_ADMIN_GROUPS", "").split(",")
    if g.strip()
]
REQUIRED_VIEWER_GROUPS = [
    g.strip().lower()
    for g in os.getenv("REQUIRED_VIEWER_GROUPS", "").split(",")
    if g.strip()
]

# --- Frontend --------------------------------------------------------------
CORS_ORIGINS = [
    o.strip()
    for o in os.getenv(
        "CORS_ORIGINS", "http://localhost:5173,http://127.0.0.1:5173"
    ).split(",")
    if o.strip()
]

# --- Access policy ---------------------------------------------------------
# The gate is the users table, not a domain rule. Only provisioned emails can
# sign in, by either method. This is what makes personal Gmail accounts safe
# to use during development.
#
# On an empty database, this one account is created as the first admin so that
# somebody can log in and provision everyone else. Ignored once users exist.
BOOTSTRAP_ADMIN_EMAIL = os.getenv("BOOTSTRAP_ADMIN_EMAIL", "").strip().lower()

# --- Password policy -------------------------------------------------------
MIN_PASSWORD_LENGTH = int(os.getenv("MIN_PASSWORD_LENGTH", "12"))
MAX_FAILED_LOGINS = int(os.getenv("MAX_FAILED_LOGINS", "5"))
LOCKOUT_MINUTES = int(os.getenv("LOCKOUT_MINUTES", "15"))
