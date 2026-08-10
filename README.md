# Artemis

Model health monitoring for an internal GCash audience. FastAPI + SQLite
backend, Svelte 5 + Vite frontend, JWT sessions.

Two sign-in doors, one token: password (bcrypt) and a Google Identity Services
popup both end in the same HS256 JWT, valid 60 minutes, with no refresh. Every
protected endpoint checks only that token.

**There is no public signup.** A row in `users` must exist before anyone can
sign in, created by an admin at `POST /admin/users`. The gate is a list, not a
domain rule — which is what makes personal Gmail accounts safe during
development.

| | |
|---|---|
| API contract | [CONTRACT.md](CONTRACT.md) — authoritative for request and response shapes |
| Backend detail | [backend/README.md](backend/README.md) — access model, security measures, known gaps |
| Google Groups | [SETUP_GOOGLE_GROUPS.md](SETUP_GOOGLE_GROUPS.md) — **blocked**, and [GROUPS_BLOCKERS.md](GROUPS_BLOCKERS.md) for why |
| Deployment | [DEPLOYMENT.md](DEPLOYMENT.md) — VPS, with backups and auth monitoring |
| Environment variables | [.env.example](.env.example) — every name is annotated |

---

## Requirements

- Python 3.12 or newer (verified on 3.14; the container image pins 3.12)
- Node 22 or newer
- Podman, only if you want the container path

## Run it — natively

Two processes, two terminals.

**Backend**

```bash
cp .env.example backend/.env
python -c "import secrets; print(secrets.token_hex(32))"    # paste as SECRET_KEY
```

Then edit `backend/.env` and set `GOOGLE_CLIENT_ID` and
`BOOTSTRAP_ADMIN_EMAIL`. The bootstrap email is the account that gets created
as the first admin on an empty database — without it nobody can log in at all,
because there is no signup endpoint.

```bash
cd backend
pip install -r requirements.txt
uvicorn main:app --reload
```

Swagger UI at <http://127.0.0.1:8000/docs> (`/swagger` redirects there).

**Frontend**

```bash
cp .env.example .env        # set VITE_GOOGLE_CLIENT_ID
npm install
npm run dev
```

<http://localhost:5173>

> `localhost` and `127.0.0.1` are different origins to both CORS and Google.
> Pick one and use it everywhere — CONTRACT.md section 7. The shipped
> `CORS_ORIGINS` allows both so a fresh clone works either way.

## Run it — Podman

```bash
cp .env.example backend/.env    # fill in SECRET_KEY, GOOGLE_CLIENT_ID, BOOTSTRAP_ADMIN_EMAIL
cp .env.example .env            # VITE_GOOGLE_CLIENT_ID
podman compose up --build
```

Backend on <http://localhost:8000>, frontend on <http://localhost:5173>. The
SQLite file lives on a named volume (`artemis-db`), so it survives
`podman compose down`. To throw the database away and re-run bootstrap:

```bash
podman compose down -v
```

Files: [compose.yaml](compose.yaml), [Containerfile](Containerfile) for the
frontend, [backend/Containerfile](backend/Containerfile) for the backend.
Both services run in development mode with source bind-mounted and `--reload`;
there is no production image, because no deployment target has been chosen.

> **Verified working on 2026-08-10** with Podman 6.0.2 on Windows 11 (WSL2,
> rootless machine). Both images build, the backend passes its healthcheck,
> bootstrap creates the admin and the demo models on the volume, and a
> password login succeeds end to end from the browser through both containers.
>
> **Windows/WSL needs one fix first — see below.** On SELinux hosts (Fedora,
> RHEL) also add `:z` to the bind mounts in `compose.yaml`, or the containers
> cannot read them.

### Windows: the netavark firewall workaround

On a fresh Podman machine on Windows, `podman compose up` fails the moment it
tries to start a container:

```
netavark (exit code 1): nftables error: "nft" did not return successfully while applying ruleset
```

Compose puts its services on a user-defined bridge network, and netavark 2.0.0
fails to install the nftables rules for it. The default network works, which is
why a plain `podman run` succeeds and only compose breaks. It is not a missing
kernel feature: the WSL2 kernel accepts nat, masquerade and forward chains
when driven by `nft` directly.

Rootless Podman does not actually need those rules — published ports go
through the userspace port forwarder and outbound traffic is NAT'd by pasta —
so turn the firewall driver off inside the machine:

```bash
podman machine ssh
mkdir -p ~/.config/containers/containers.conf.d
printf '[network]\nfirewall_driver = "none"\n' > ~/.config/containers/containers.conf.d/99-firewall-driver.conf
exit
podman machine stop && podman machine start
```

It has to live in `~/.config` inside the machine, not
`/etc/containers/containers.conf.d/` — `podman machine start` wipes that
directory. The restart is required; the API service reads the config once at
startup.

This is per-machine configuration, not part of the repo, so **every developer
on Windows has to do it once**. `iptables` is not an option here: the machine
image ships nftables only.

## Google sign-in setup

<https://console.cloud.google.com> → **APIs & Services → Credentials → Create
Credentials → OAuth client ID → Web application**.

Under **Authorized JavaScript origins** add the *frontend* origin,
`http://localhost:5173` — not the backend's. No redirect URI and no client
secret are needed: the popup hands the ID token to the browser and the backend
only verifies it.

Put the same client ID in two places: `GOOGLE_CLIENT_ID` in `backend/.env`
(the backend verifies against it) and `VITE_GOOGLE_CLIENT_ID` in the root
`.env` (the frontend needs it to render the button). Leave the frontend one
blank and the UI degrades to password-only and says so.

### Logging in before you have a client ID

On a fresh database the only account is the bootstrap admin, and it is created
**with no password** — Google sign-in only. So with a placeholder client ID
there is no way to log in at all, which is a bad thing to discover during a
live demo.

Either set up the real client ID first, or create a password account directly:

```bash
podman exec -it artemis-backend-1 python
```

```python
from database import SessionLocal, User
from auth import hash_password
db = SessionLocal()
db.add(User(email="you@example.com", name="You", role="admin",
            password_hash=hash_password("something-at-least-12-chars"),
            must_change_password=False))
db.commit()
```

Use a password you would be willing to have sitting in a dev database, and
delete the account when you are done with it. Once you can log in as an admin,
provision everyone else properly through `POST /admin/users`.

## Tests

```bash
cd backend
pip install -r requirements.txt
pytest
```

Eight tests in [backend/tests/test_auth.py](backend/tests/test_auth.py),
covering password login and the JWT it returns, the deliberately generic
failure message for both unknown emails and wrong passwords, disabled
accounts, lockout, Google login linking to a provisioned user, rejection of an
unprovisioned one, and the `/swagger` redirect. Google verification is mocked,
so the suite never calls Google and needs no credentials.

There are no frontend tests. `npm run build` is the only check on that side.

CI runs both on every push and pull request:
[.github/workflows/test.yml](.github/workflows/test.yml). It also refuses to
pass if the test suite is ever empty, and fails the build if a `.env`, a
database, or a service account key is ever committed.

## Known gaps

Documented, not accidental. Detail in [backend/README.md](backend/README.md):
no refresh tokens, no token revocation, no email password reset, no HTTPS, no
audit log, no migrations, and SQLite is single-writer.

## Blocked

**Google Groups is implemented but switched off.** Group membership gates
login — it decides both whether you can sign in and what role you get — and a
`users` row is created on first successful sign-in. The code defects are
fixed and the logic is covered by tests with mocked directory payloads.

What it has never done is talk to Google. No Workspace domain has been
available to this project, so no Admin Directory call has ever succeeded.
`GOOGLE_GROUPS_ENABLED` stays `false` until a Workspace super-admin authorizes
domain-wide delegation (step 5 of
[SETUP_GOOGLE_GROUPS.md](SETUP_GOOGLE_GROUPS.md)).

Turning it on before then denies every Google sign-in: the lookup fails, and a
failed lookup is deliberately treated as a refusal rather than as "no groups".
Password login still works and is the intended way back in.

Design and rationale: [GROUPS_DESIGN.md](GROUPS_DESIGN.md). Remaining
prerequisites and the recovery procedure if administrators get stranded:
[GROUPS_BLOCKERS.md](GROUPS_BLOCKERS.md).

**CONTRACT.md section 0 has an unfilled expiry date** — "Swap to `@gcash` work
accounts by \_\_\_\_\_\_". The swap is confirmed as coming, but as of
2026-08-10 no date has been recorded, so nothing can be sequenced against it.

**The frontend container has no production build stage.** `Containerfile`
runs Vite's dev server, which is correct for local work and wrong for a public
deployment. Adding a build stage is frontend-adjacent, so agree it with
Person 2 — see [DEPLOYMENT.md](DEPLOYMENT.md) step 3.

## Known mismatches, not yet fixed

Reported rather than patched:

- **Token storage.** CONTRACT.md specifies `sessionStorage` in three places.
  `src/App.svelte` writes the JWT to `localStorage` under
  `artemis.access_token`. (Person 2)
- **Frontend API base variable.** CONTRACT.md section 0 calls it
  `VITE_API_BASE`; the code reads `VITE_API_BASE_URL`. Setting the documented
  name has no effect. (Person 2, and a contract fix)
- **`GET /auth/me` response.** CONTRACT.md section 5 documents it without a
  `groups` field; `schemas.UserOut` has one. Additive, so nothing breaks, but
  the contract calls itself authoritative. Needs a v3. (Person 1 + 2)

## Who owns what

| Area | Owner |
|---|---|
| Backend (`auth.py`, `main.py`, `database.py`, `schemas.py`) | Person 1 |
| Frontend (`src/`, `vite.config.ts`, `index.html`) | Person 2 |
| DevOps, docs, deployment (`.github/`, containers, `.env.example`, `.gitignore`, READMEs) | Person 3 |
