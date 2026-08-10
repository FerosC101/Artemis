# API contract v3 — Artemis (DRAFT, not yet signed off)

Shared agreement between backend (FastAPI + SQLite) and frontend (Svelte).
**This replaces v2.** Four things changed — see §1. Nothing in the request or
response shapes breaks; v3 is a correction of the document, not of the API.

> **Draft status.** Written by Person 3 on 2026-08-10 from the code as it
> actually is. Needs Person 1's sign-off before it replaces `CONTRACT.md`.
> One value is still missing and only Person 1 can supply it — see §0.

---

## 0. Settled decisions

| Decision | Value |
|---|---|
| Login methods | Password **and** Google, both supported |
| Google flow | **Popup** (Google Identity Services). No redirect, no router needed. |
| Signup | **None.** Admins provision accounts. |
| Token storage | `sessionStorage` |
| Backend base URL (dev) | `http://127.0.0.1:8000` → frontend `VITE_API_BASE_URL` |
| Frontend dev URL | `http://localhost:5173` → backend `CORS_ORIGINS` |
| Database | SQLite (`artemis.db`), persists across restarts |

**Open, with an expiry:** sign-in currently uses personal Google accounts.
The swap to `@gcash` work accounts is confirmed as coming. **Date: \_\_\_\_\_\_
— still to fill in.** Until it has a date, nothing that depends on Workspace
accounts can be scheduled, and Google Groups depends on all of it. If the date
passes without the swap, that becomes a decision to make explicitly, not a
default to drift into.

**Decided 2026-08-10 — group membership is authoritative for Google sign-ins.**
v2 left this contradictory: `authenticate_google()` refused to touch `role`
while the login handler overwrote it from group membership a few lines later.
Groups now wins, and being in no relevant group means no access rather than a
downgrade to viewer. Password login is the exception and is unchanged. See §8.

---

## 1. What changed from v2

1. **The frontend base-URL variable is named `VITE_API_BASE_URL`**, not
   `VITE_API_BASE`. v2 documented a name the code has never read; setting it
   had no effect. The code was right, the contract was wrong.
2. **`GET /auth/me` includes a `groups` array.** Additive — it has been in
   `schemas.UserOut` for a while and v2 simply did not document it. Existing
   clients are unaffected.
3. **The role source of truth is settled**: group membership decides, for
   Google sign-ins. v2 left two parts of the code contradicting each other.
   See §0 and §8.
4. **The group-gated login model is documented**, including the fact that it
   is implemented but not yet switched on. See §8.

Nothing here requires a frontend or backend code change **except** the one
carried over from v2 and still not done: the JWT must live in
`sessionStorage`. The code currently writes it to `localStorage`.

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

Unchanged from v2.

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
  "groups": [],
  "last_login_at": "2026-08-05T09:14:22"
}
```

`role` is `"viewer"` or `"admin"`. `name` and `picture` may be `null`.
`has_password` / `has_google` tell you which sign-in methods this account has
linked — useful for an account settings screen.

**`groups`** is an array of Google Group email addresses, lowercase. It is
**always `[]` while `GOOGLE_GROUPS_ENABLED` is `false`** (§8), which is the
case today — so treat a non-empty value as something you have not yet seen in
the wild. It is stored in the database as a comma-separated string and split
back into an array on the way out, so the API shape is a real array either
way.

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

Unchanged from v2. All errors are `{ "detail": "..." }` — **except 422**,
where `detail` is an array of field errors. Handle both shapes.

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

---

## 8. Google Groups — implemented, not yet switched on

`GOOGLE_GROUPS_ENABLED` is `false` and stays that way until a Workspace
super-admin authorizes domain-wide delegation. Until then, `groups` is always
`[]` and roles come from the `users` table.

**When it is switched on**, Google sign-in behaves like this:

1. The ID token's `hd` claim must match the Workspace domain, or **403**.
   Personal accounts carry no `hd` claim and are refused here, before any
   Admin API call.
2. Group membership is looked up. If the directory cannot be reached, **503** —
   never a denial, because an outage is not a permissions decision.
3. Membership of an admin group gives `admin`; a viewer group gives `viewer`;
   admin wins if both. Membership of neither is **403** — not a downgrade.
4. A `users` row is created on first successful sign-in. Admins no longer
   pre-provision accounts for Google users.
5. Group membership will not demote the last remaining administrator.

**Password login is unaffected** and does not consult groups. It is the
deliberate break-glass path: only an admin can set a password, and there is no
public signup. Its role still comes from the `users` table.

For the frontend nothing changes except which errors to expect on
`/auth/google/id-token`: 403 now also means "not in a group that grants
access", and 503 means "try again shortly", not "you are not allowed". Both
should show a message rather than logging the user out.

Rationale: [GROUPS_DESIGN.md](GROUPS_DESIGN.md). Remaining prerequisites:
[GROUPS_BLOCKERS.md](GROUPS_BLOCKERS.md).
