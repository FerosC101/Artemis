"""
Artemis — model health monitoring backend
=========================================

Two ways to sign in, both ending in the same JWT:

  1. POST /auth/login            email + password
  2. POST /auth/google/id-token  Google Identity Services credential

There is no public signup. Admins create accounts at POST /admin/users.
That is the access gate: only provisioned emails can sign in, by either
method. It also means personal Google accounts are safe to use during
development without opening the door to every Gmail address on earth.

Run:  uvicorn main:app --reload
Docs: http://127.0.0.1:8000/docs
"""

from contextlib import asynccontextmanager
from datetime import datetime, timezone
from typing import Annotated

from dotenv import load_dotenv

load_dotenv()  # must run before config is imported

from fastapi import Depends, FastAPI, HTTPException, status  # noqa: E402
from fastapi.middleware.cors import CORSMiddleware  # noqa: E402
from fastapi.responses import RedirectResponse  # noqa: E402
from sqlalchemy import select  # noqa: E402
from sqlalchemy.orm import Session  # noqa: E402

import auth  # noqa: E402
import config  # noqa: E402
import database  # noqa: E402
import schemas  # noqa: E402
from database import MetricReading, MonitoredModel, User  # noqa: E402


def _warn_if_bootstrap_admin_cannot_sign_in() -> None:
    """Catch the configuration that strands the break-glass admin.

    The bootstrap admin is created with no password, so Google is its only way
    in. But the domain check rejects any account without a matching `hd`
    claim, and it runs before the group break-glass applies. Point
    BOOTSTRAP_ADMIN_EMAIL at an address outside the Workspace domain and that
    account can never sign in by either method — on a fresh database that
    means nobody can, because there is no public signup.
    """
    domain = config.GOOGLE_WORKSPACE_DOMAIN
    email = config.BOOTSTRAP_ADMIN_EMAIL
    if not domain or not email:
        return
    if not email.endswith("@" + domain):
        print(
            f"[config] WARNING: BOOTSTRAP_ADMIN_EMAIL ({email}) is outside "
            f"GOOGLE_WORKSPACE_DOMAIN ({domain}). That account is created "
            f"without a password and will be refused at the domain check, so "
            f"it cannot sign in at all. Use an @{domain} address, or give it "
            f"a password before enabling the domain check."
        )


def bootstrap() -> None:
    """
    On an empty database, create the first admin and two demo models so there
    is something to log into. Does nothing once any user exists.
    """
    database.create_tables()
    _warn_if_bootstrap_admin_cannot_sign_in()
    with database.SessionLocal() as db:
        if db.scalar(select(User).limit(1)) is None and config.BOOTSTRAP_ADMIN_EMAIL:
            db.add(User(email=config.BOOTSTRAP_ADMIN_EMAIL, role="admin", name="Bootstrap Admin"))
            print(f"[bootstrap] created admin {config.BOOTSTRAP_ADMIN_EMAIL} (Google sign-in only)")
        if db.scalar(select(MonitoredModel).limit(1)) is None:
            db.add_all([
                MonitoredModel(model_id="churn-v3", name="Customer Churn Classifier",
                               status="healthy", accuracy=0.912, drift_score=0.04,
                               latency_p95_ms=42.0),
                MonitoredModel(model_id="fraud-v1", name="Transaction Fraud Detector",
                               status="degraded", accuracy=0.774, drift_score=0.31,
                               latency_p95_ms=118.5),
            ])
        db.commit()


@asynccontextmanager
async def lifespan(app: FastAPI):
    bootstrap()
    yield


app = FastAPI(
    title="Artemis — Model Health Monitoring",
    version="0.3.0",
    description=(
        "Authentication, user provisioning, and model health monitoring API "
        "for the Artemis MLOps dashboard."
    ),
    lifespan=lifespan,
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=config.CORS_ORIGINS,
    allow_credentials=False,  # we use bearer tokens, not cookies
    allow_methods=["*"],
    allow_headers=["*"],
)

DbDep = Annotated[Session, Depends(database.get_db)]
CurrentUser = Annotated[User, Depends(auth.get_current_user)]
AdminUser = Annotated[User, Depends(auth.require_role("admin"))]


def _to_out(user: User) -> schemas.UserOut:
    groups_list = []
    if user.groups:
        groups_list = [g.strip() for g in user.groups.split(',') if g.strip()]
    return schemas.UserOut(
        id=user.id, email=user.email, name=user.name, picture=user.picture,
        role=user.role, disabled=user.disabled,
        has_password=user.password_hash is not None,
        has_google=user.google_sub is not None,
        must_change_password=user.must_change_password,
        last_login_at=user.last_login_at,
        groups=groups_list,
    )


# ===========================================================================
# AUTH
# ===========================================================================
@app.post("/auth/login", response_model=schemas.TokenResponse, tags=["auth"])
async def login(body: schemas.LoginRequest, db: DbDep):
    """Password login. Takes JSON, not form data."""
    user = auth.authenticate_password(db, body.email, body.password)
    return schemas.TokenResponse(
        access_token=auth.create_access_token(user),
        must_change_password=user.must_change_password,
    )


@app.post("/auth/google/id-token", response_model=schemas.TokenResponse, tags=["auth"])
async def google_login(body: schemas.GoogleLoginRequest, db: DbDep):
    """Google popup login. The frontend sends the `credential` from Google."""
    claims = auth.verify_google_id_token(body.credential)

    if not config.GOOGLE_GROUPS_ENABLED:
        # Legacy path: the users table is the gate, roles are hand-set.
        user = auth.authenticate_google(db, claims)
        return schemas.TokenResponse(
            access_token=auth.create_access_token(user),
            must_change_password=user.must_change_password,
        )

    # Group-gated path. Order matters: the domain check is free and needs no
    # service account, so it runs before anything touches Google's API.
    auth.enforce_workspace_domain(claims)
    email = claims["email"].lower()

    try:
        groups = auth.fetch_user_groups(email)
    except auth.GroupsUnavailable as exc:
        # Fail closed, but say so. Returning "no groups" here would deny the
        # login while implying the directory had answered.
        print(f"[Groups] directory unavailable for {email}: {exc}")
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Could not check your access groups right now. Try again shortly.",
        )

    group_role = auth.assign_role_from_groups(email, groups)
    if group_role is None:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Your account is not in a group that grants access to Artemis.",
        )

    user = auth.authenticate_google(db, claims, group_role=group_role)
    user.groups = ",".join(groups)
    db.commit()

    return schemas.TokenResponse(
        access_token=auth.create_access_token(user),
        must_change_password=user.must_change_password,
    )


@app.get("/auth/me", response_model=schemas.UserOut, tags=["auth"])
async def read_me(user: CurrentUser):
    """Cheap 'is my token still valid, and who am I?' check."""
    return _to_out(user)


@app.post("/auth/change-password", tags=["auth"])
async def change_password(body: schemas.ChangePasswordRequest, user: CurrentUser, db: DbDep):
    """Requires the current password even though you are already logged in —
    otherwise a stolen token could permanently take over the account."""
    if user.password_hash is None:
        raise HTTPException(status_code=400, detail="This account has no password set")
    if not auth.verify_password(body.current_password, user.password_hash):
        raise HTTPException(status_code=401, detail="Current password is incorrect")
    user.password_hash = auth.hash_password(body.new_password)
    user.must_change_password = False
    db.commit()
    return {"detail": "Password updated"}


@app.get("/swagger", include_in_schema=False)
async def swagger_ui_alias():
    """Compatibility alias for teams that ask for Swagger by name."""
    return RedirectResponse(url="/docs")


# ===========================================================================
# ADMIN — user provisioning
# ===========================================================================
@app.get("/admin/users", response_model=list[schemas.UserOut], tags=["admin"])
async def list_users(_: AdminUser, db: DbDep):
    return [_to_out(u) for u in db.scalars(select(User).order_by(User.email))]


@app.post("/admin/users", response_model=schemas.UserOut, status_code=201, tags=["admin"])
async def create_user(body: schemas.CreateUserRequest, _: AdminUser, db: DbDep):
    """
    The access gate. Someone must appear here before they can sign in at all,
    by password or by Google.

    Omit initial_password and the account is Google-only, which is the safer
    default — nothing to leak, nothing to reset.
    """
    email = body.email.lower()
    if db.scalar(select(User).where(User.email == email)):
        raise HTTPException(status_code=409, detail="A user with that email already exists")

    user = User(
        email=email, name=body.name, role=body.role,
        password_hash=auth.hash_password(body.initial_password) if body.initial_password else None,
        must_change_password=body.initial_password is not None,
    )
    db.add(user)
    db.commit()
    db.refresh(user)
    return _to_out(user)


@app.patch("/admin/users/{user_id}", response_model=schemas.UserOut, tags=["admin"])
async def update_user(user_id: int, body: schemas.UpdateUserRequest, admin: AdminUser, db: DbDep):
    user = db.get(User, user_id)
    if user is None:
        raise HTTPException(status_code=404, detail="User not found")
    if user.id == admin.id and (body.role == "viewer" or body.disabled):
        # Stops the last admin locking themselves out of their own platform.
        raise HTTPException(status_code=400, detail="You cannot demote or disable yourself")
    if body.role is not None:
        user.role = body.role
    if body.disabled is not None:
        user.disabled = body.disabled
    db.commit()
    return _to_out(user)


@app.post("/admin/users/{user_id}/set-password", tags=["admin"])
async def admin_set_password(user_id: int, body: schemas.SetPasswordRequest, _: AdminUser, db: DbDep):
    """Sets a temporary password. The user is forced to change it on next login."""
    user = db.get(User, user_id)
    if user is None:
        raise HTTPException(status_code=404, detail="User not found")
    user.password_hash = auth.hash_password(body.new_password)
    user.must_change_password = True
    user.failed_logins = 0
    user.locked_until = None
    db.commit()
    return {"detail": "Temporary password set. The user must change it at next login."}


# ===========================================================================
# MONITORING
# ===========================================================================
@app.get("/models", response_model=list[schemas.ModelHealthOut], tags=["monitoring"])
async def list_models(_: CurrentUser, db: DbDep):
    return list(db.scalars(select(MonitoredModel).order_by(MonitoredModel.model_id)))


@app.get("/models/{model_id}", response_model=schemas.ModelHealthOut, tags=["monitoring"])
async def get_model(model_id: str, _: CurrentUser, db: DbDep):
    model = db.get(MonitoredModel, model_id)
    if model is None:
        raise HTTPException(status_code=404, detail="Model not found")
    return model


@app.get("/models/{model_id}/history", response_model=list[schemas.ReadingOut], tags=["monitoring"])
async def get_history(model_id: str, _: CurrentUser, db: DbDep, limit: int = 100):
    """Past readings, newest first — for drawing trend lines."""
    if db.get(MonitoredModel, model_id) is None:
        raise HTTPException(status_code=404, detail="Model not found")
    return list(db.scalars(
        select(MetricReading)
        .where(MetricReading.model_id == model_id)
        .order_by(MetricReading.recorded_at.desc())
        .limit(min(limit, 1000))
    ))


@app.post("/models/{model_id}/metrics", response_model=schemas.ModelHealthOut, tags=["monitoring"])
async def submit_metrics(
    model_id: str, body: schemas.MetricSubmission, admin: AdminUser, db: DbDep
):
    """Writes require the admin role. Also appends to the history table."""
    model = db.get(MonitoredModel, model_id)
    if model is None:
        raise HTTPException(status_code=404, detail="Model not found")

    if body.drift_score > 0.50:
        new_status = "failing"
    elif body.drift_score > 0.25 or body.accuracy < 0.80:
        new_status = "degraded"
    else:
        new_status = "healthy"

    model.accuracy = body.accuracy
    model.drift_score = body.drift_score
    model.latency_p95_ms = body.latency_p95_ms
    model.status = new_status
    model.last_checked = datetime.now(timezone.utc)

    db.add(MetricReading(
        model_id=model_id, accuracy=body.accuracy, drift_score=body.drift_score,
        latency_p95_ms=body.latency_p95_ms, status=new_status, submitted_by=admin.id,
    ))
    db.commit()
    db.refresh(model)
    return model


@app.get("/health", tags=["meta"])
async def health():
    return {"status": "ok"}
