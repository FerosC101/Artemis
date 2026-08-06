"""
The API's public shapes.

These are separate from the database tables on purpose. The table has a
password_hash column; this file makes sure it can never accidentally be sent
to a browser, because UserOut simply has no field for it.
"""

from datetime import datetime
from typing import Literal

from pydantic import BaseModel, ConfigDict, EmailStr, Field

import config

Role = Literal["viewer", "admin"]
Status = Literal["healthy", "degraded", "failing"]


# --- auth ------------------------------------------------------------------
class LoginRequest(BaseModel):
    email: EmailStr
    password: str


class GoogleLoginRequest(BaseModel):
    credential: str  # the ID token from Google Identity Services


class TokenResponse(BaseModel):
    access_token: str
    token_type: str = "bearer"
    must_change_password: bool = False


class ChangePasswordRequest(BaseModel):
    current_password: str
    new_password: str = Field(min_length=config.MIN_PASSWORD_LENGTH, max_length=128)


# --- users -----------------------------------------------------------------
class UserOut(BaseModel):
    """Safe to send to a browser. Note the absence of password_hash."""

    model_config = ConfigDict(from_attributes=True)

    id: int
    email: str
    name: str | None
    picture: str | None
    role: Role
    disabled: bool
    has_password: bool = False
    has_google: bool = False
    must_change_password: bool = False
    groups: list[str] = []  # Google Groups membership
    last_login_at: datetime | None = None


class CreateUserRequest(BaseModel):
    email: EmailStr
    name: str | None = None
    role: Role = "viewer"
    # Optional. Omit it and the user can only sign in with Google.
    initial_password: str | None = Field(
        default=None, min_length=config.MIN_PASSWORD_LENGTH, max_length=128
    )


class UpdateUserRequest(BaseModel):
    role: Role | None = None
    disabled: bool | None = None


class SetPasswordRequest(BaseModel):
    new_password: str = Field(min_length=config.MIN_PASSWORD_LENGTH, max_length=128)


# --- monitoring ------------------------------------------------------------
class ModelHealthOut(BaseModel):
    model_config = ConfigDict(from_attributes=True, protected_namespaces=())

    model_id: str
    name: str
    status: Status
    accuracy: float
    drift_score: float
    latency_p95_ms: float
    last_checked: datetime


class MetricSubmission(BaseModel):
    accuracy: float = Field(ge=0.0, le=1.0)
    drift_score: float = Field(ge=0.0)
    latency_p95_ms: float = Field(ge=0.0)


class ReadingOut(BaseModel):
    model_config = ConfigDict(from_attributes=True, protected_namespaces=())

    accuracy: float
    drift_score: float
    latency_p95_ms: float
    status: Status
    recorded_at: datetime
