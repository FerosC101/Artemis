# Artemis — backend

Model health monitoring API. FastAPI + SQLite.
Sign-in by password or Google. Accounts are provisioned by admins; there is no
public signup.

```
config.py     settings from environment
database.py   SQLAlchemy tables + session handling
schemas.py    the API's public JSON shapes
auth.py       passwords, Google verification, JWTs, role checks
main.py       routes
```

## Run it

```bash
cp .env.example .env
python -c "import secrets; print(secrets.token_hex(32))"   # → SECRET_KEY
# set BOOTSTRAP_ADMIN_EMAIL to the Google account you'll log in with
pip install -r requirements.txt
uvicorn main:app --reload
```

First start creates `artemis.db`, one admin account, and two demo models.
Swagger docs at <http://127.0.0.1:8000/docs>. `/swagger` also redirects there
for teams that use the Swagger name.

The bootstrap admin has **no password** — sign in with Google, then provision
everyone else from `POST /admin/users`.

## Google setup

1. <https://console.cloud.google.com> → **APIs & Services → Credentials**
2. **Create Credentials → OAuth client ID → Web application**
3. Under **Authorized JavaScript origins**, add `http://localhost:5173`
   (the frontend's origin — not the backend's)
4. Copy the **client ID** into `.env`

No redirect URI and no client secret are needed: the popup flow gives the
browser the ID token directly, and the backend only verifies it.

## The access model

There is one gate, and it is the `users` table.

- An admin creates a row for someone's email
- That person can then sign in with a password, with Google, or both
- Anyone not in the table is refused, regardless of how valid their Google
  account is

This is why no email-domain rule is needed, and why personal Gmail accounts
are safe to use during development: the door is a list, not a domain.

It also closes the classic dual-login hole. If people could self-register,
someone could claim an email they don't own with a password account, and the
real owner's later Google sign-in would silently link into it. Provisioning
removes that path entirely — an admin vouched for the address first.

## Security measures in place

- bcrypt password hashing, minimum 12 characters
- Account lockout after 5 failed attempts (15 minutes)
- Login failures are indistinguishable between "no such user" and "wrong
  password", with equalised timing, so the endpoint can't be used to discover
  who has an account
- Google ID tokens verified against Google's public keys, with `aud`, `iss`
  and `exp` all checked
- `password_hash` has no field in any response schema, so it cannot leak
- Disabling an account takes effect immediately, not at token expiry
- Admins cannot demote or disable themselves (no lockout of the last admin)
- Metric submissions are append-only in `metric_readings`, attributed to a user

## Tests

```bash
pip install -r requirements.txt
pytest
```

The auth tests use a local test SQLite database and mock Google ID-token
verification, so they do not call Google.

## Not done yet

- **No refresh tokens.** Hard logout at 60 minutes.
- **No token revocation.** A stolen token works until it expires.
- **No password reset by email.** An admin sets a temporary one.
- **No request rate limiting** beyond per-account login lockout.
- **No HTTPS.** Bearer tokens over plain HTTP are readable in transit. Required
  before this is reachable by anyone but you.
- **No audit log** of admin actions (who provisioned or promoted whom).
- **No migrations.** Tables are created on first run; changing a column later
  means adding Alembic or recreating the database.
- **SQLite** is single-writer. Fine for one process; revisit if this ends up
  behind multiple workers.
