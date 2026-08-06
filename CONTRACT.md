# API contract v2 — Artemis

Shared agreement between backend (FastAPI + SQLite) and frontend (Svelte).
**This replaces v1.** Three things changed materially — see §1.

---

## 0. Settled decisions

| Decision | Value |
|---|---|
| Login methods | Password **and** Google, both supported |
| Google flow | **Popup** (Google Identity Services). No redirect, no router needed. |
| Signup | **None.** Admins provision accounts. |
| Token storage | `sessionStorage` |
| Backend base URL (dev) | `http://127.0.0.1:8000` → frontend `VITE_API_BASE` |
| Frontend dev URL | `http://localhost:5173` → backend `CORS_ORIGINS` |
| Database | SQLite (`artemis.db`), persists across restarts |

**Open, with an expiry:** sign-in currently uses personal Google accounts.
Swap to `@gcash` work accounts by ______. If that date passes without the
swap, that becomes a decision to make explicitly, not a default to drift into.

---

## 1. What changed from v1

1. **Password login is back**, and it takes **JSON**, not form-encoded data.
   v1 used `application/x-www-form-urlencoded`; v2 does not.
2. **The redirect flow is gone.** No `/auth/google/login`, no
   `/auth/google/callback`, no `#token=` fragment, no callback route needed.
   The popup endpoint replaces all of it.
3. **`/auth/dev-login` is gone.** Ask an admin for a real account instead.

---

## 2. Who owns what

| | Backend | Frontend |
|---|---|---|
| Google client ID | verifies against it | needs it for the popup button (public, safe) |
| Password hashes | stores them (bcrypt) | never sees them |
| Verifying Google's signature | yes | never |
| Deciding who is admin | yes | display only |
| Storing the JWT | no | yes, `sessionStorage` |
| Attaching `Authorization` header | no | yes |

The frontend can decode the JWT to show a name or hide an admin button. **That
is cosmetic.** Every real check happens on the backend. Hiding a button is not
security.

---

## 3. Login

### Password

```js
const res = await fetch(`${API_BASE}/auth/login`, {
  method: "POST",
  headers: { "Content-Type": "application/json" },
  body: JSON.stringify({ email, password }),
});
// 200 → { access_token, token_type, must_change_password }
// 401 → wrong email OR wrong password (deliberately indistinguishable)
// 429 → too many failed attempts, locked for 15 minutes
```

### Google

Render the Google Identity Services button with the client ID, take the
`credential` it hands back, and POST it:

```js
const res = await fetch(`${API_BASE}/auth/google/id-token`, {
  method: "POST",
  headers: { "Content-Type": "application/json" },
  body: JSON.stringify({ credential }),
});
// 200 → same shape as above
// 403 → verified Google account, but not provisioned on this platform
```

**Handle 403 explicitly.** It is not an error state — it is the expected
response for anyone who has not been added yet. Show "Ask an admin for
access", not "something went wrong".

### After either

```js
sessionStorage.setItem("token", access_token);
if (must_change_password) navigate("/change-password");  // block other routes
```

### Every subsequent request

```js
fetch(`${API_BASE}/models`, {
  headers: { Authorization: `Bearer ${sessionStorage.getItem("token")}` },
});
```

Tokens last **60 minutes** with no refresh. On 401, clear storage and return
to login.

---

## 4. Endpoints

| Method | Path | Access |
|---|---|---|
| GET | `/health` | public |
| POST | `/auth/login` | public |
| POST | `/auth/google/id-token` | public |
| GET | `/auth/me` | any user |
| POST | `/auth/change-password` | any user |
| GET | `/models` | any user |
| GET | `/models/{id}` | any user |
| GET | `/models/{id}/history?limit=100` | any user |
| POST | `/models/{id}/metrics` | **admin** |
| GET | `/admin/users` | **admin** |
| POST | `/admin/users` | **admin** |
| PATCH | `/admin/users/{id}` | **admin** |
| POST | `/admin/users/{id}/set-password` | **admin** |

---

## 5. Shapes

`GET /auth/me` →

```json
{
  "id": 2,
  "email": "bob@gcash.com",
  "name": "Bob Santos",
  "picture": "https://lh3.googleusercontent.com/...",
  "role": "viewer",
  "disabled": false,
  "has_password": true,
  "has_google": true,
  "must_change_password": false,
  "last_login_at": "2026-08-05T09:14:22"
}
```

`role` is `"viewer"` or `"admin"`. `name` and `picture` may be `null`.
`has_password` / `has_google` tell you which sign-in methods this account has
linked — useful for an account settings screen.

`GET /models` → array of:

```json
{
  "model_id": "fraud-v1",
  "name": "Transaction Fraud Detector",
  "status": "degraded",
  "accuracy": 0.774,
  "drift_score": 0.31,
  "latency_p95_ms": 118.5,
  "last_checked": "2026-08-05T09:14:22"
}
```

`status` is exactly `"healthy" | "degraded" | "failing"` — map straight to
three UI states. Timestamps are UTC ISO-8601.

`GET /models/{id}/history` → newest first, for trend lines:

```json
[{ "accuracy": 0.774, "drift_score": 0.31, "latency_p95_ms": 118.5,
   "status": "degraded", "recorded_at": "2026-08-05T09:14:22" }]
```

`POST /admin/users` body — omit `initial_password` for a Google-only account:

```json
{ "email": "new@gcash.com", "name": "New Person",
  "role": "viewer", "initial_password": "TempPassw0rd!" }
```

---

## 6. Errors

All errors are `{ "detail": "..." }` — **except 422**, where `detail` is an
array of field errors. Handle both shapes.

| Code | Meaning | Frontend should |
|---|---|---|
| 401 | no token / expired / bad credentials | clear token, go to login |
| 403 | logged in but not permitted, **or** not provisioned | show a message — **do not log out** |
| 409 | email already exists, or Google account conflict | show the message |
| 422 | body failed validation | show per-field errors |
| 429 | account locked from failed logins | show "try again in 15 minutes" |

Conflating 401 and 403 produces logout loops where a viewer clicking an admin
button gets bounced to the login screen. They are different.

---

## 7. Things that will bite

- **CORS.** Origin not in `CORS_ORIGINS` → the browser blocks it before it
  leaves. Backend logs nothing. Check the browser console.
- **`localhost` ≠ `127.0.0.1`** to both CORS and Google. Pick one, everywhere.
- **Password minimum is 12 characters.** Validate client-side too, or users
  will hit a 422 they don't understand.
- **Roles are baked into the token at login.** A promotion takes effect at
  next login. *Disabling* an account is checked live and takes effect at once.
- **There is no logout endpoint.** Stateless JWTs cannot be revoked. Logout =
  the frontend discarding the token.
- **First run bootstraps one admin** from `BOOTSTRAP_ADMIN_EMAIL`, Google-only,
  no password. That account provisions everyone else.
