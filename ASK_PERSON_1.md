# What I need from Person 1

From Person 3 (DevOps/docs), updated 2026-08-10. Person 1 is also covering the
frontend, so item 4 is Person 2's old territory.

**This list changed.** It used to open with "don't fix the argument-count bug
in the Google login handler, it's the only thing preventing an admin lockout".
That bug is now fixed properly, along with the lockout, so that warning is
gone. Item 1 is a review request instead.

---

## 1. Review the Google Groups rework

I was given authority for design changes and used it. This touches `auth.py`,
`main.py` and `config.py`, which are normally yours, so please read it rather
than just merging it.

**What changed in behaviour:** group membership now gates login. Being in an
allowed group decides both whether you can sign in and what role you get, and
a `users` row is created on first successful sign-in. Manual provisioning is
no longer the gate for Google sign-ins.

The reasoning is in [GROUPS_DESIGN.md](GROUPS_DESIGN.md). The parts most worth
your attention:

- **No matching group means 403, not `viewer`.** The old default is what armed
  the demotion bug.
- **A domain check runs first.** Google puts an `hd` claim on tokens issued to
  Workspace accounts. Checking it costs nothing, needs no service account, and
  means a directory outage can only narrow access, never widen it.
- **A directory failure returns 503**, not a denial. `fetch_user_groups()`
  raises instead of returning `[]`, so an outage cannot masquerade as a
  permissions decision.
- **The last admin cannot be demoted by a group change**, matching what
  `PATCH /admin/users/{id}` already enforced.
- **`BOOTSTRAP_ADMIN_EMAIL` is always admin** regardless of membership. Without
  it, one mistyped group name locks out everyone including whoever would fix
  the group names.
- **Password login deliberately bypasses Groups.** Only an admin can set a
  password and there is no public signup, so it is a controlled break-glass
  path. Say so if you disagree — it is the deliberate hole in the model.

20 tests pass, 12 of them new. The last-admin guard is mutation-tested: with
the guard removed the test fails, so it is checking behaviour rather than
passing by accident.

**Not verified: anything that talks to Google.** There is still no Workspace
domain available, so no Admin Directory call has ever succeeded.
`GOOGLE_GROUPS_ENABLED` stays `false`.

## 2. Give me the date for the Workspace swap

`CONTRACT.md` §0 still reads "Swap to `@gcash` work accounts by \_\_\_\_\_\_".
I'm told the swap is coming, which is good, but a confirmed intention with no
date can't be sequenced against — and Groups cannot be verified until it
happens.

A rough target is fine. A blank is not.

## 3. Sign off contract v3

[CONTRACT_v3_DRAFT.md](CONTRACT_v3_DRAFT.md) is ready. No endpoint or response
shape changes, so nothing breaks:

- The frontend variable is `VITE_API_BASE_URL`. v2 documented `VITE_API_BASE`,
  which the code has never read. The code was right.
- `GET /auth/me` returns a `groups` array. Additive; it has been in
  `schemas.UserOut` for a while and v2 just didn't mention it.
- A new §8 documents the group-gated login model.

## 4. Move the JWT to sessionStorage (frontend)

`src/App.svelte` stores the token in `localStorage` under
`artemis.access_token`. The contract specifies `sessionStorage` in three
places. Confirmed in a browser — `sessionStorage` is empty.

`sessionStorage` was the deliberate choice: it clears when the tab closes.
With no token revocation and a 60-minute expiry, that is the only thing
limiting a stolen token's life.

This is the last item from the original list that is still untouched.

## 5. Help me get to a Workspace super-admin

Enabling Groups needs one action from whoever administers `gcash.com`: Admin
console → Security → API Controls → Domain-wide delegation, authorizing the
service account's client ID for these two scopes:

```
https://www.googleapis.com/auth/admin.directory.group.readonly
https://www.googleapis.com/auth/admin.directory.group.member.readonly
```

They also need to tell us which admin address the service account should
impersonate, and create `artemis-admins@gcash.com` and
`artemis-viewers@gcash.com`.

I'm not a Workspace admin and shouldn't be. If you know who to ask, that is
faster than me finding out.

---

## Flagging, not asking

- **No migrations.** The first schema change against a database with real data
  in it will hurt, and the Groups work added a column's worth of meaning to
  `users.groups`. Alembic before that, not after.
- **Scope question.** My boundary names `auth.py`, `main.py`, `database.py`,
  `schemas.py` as yours. It doesn't mention `config.py`, `requirements.txt` or
  `backend/tests/`, and this change touched the first and third. I've treated
  all of the backend as yours. Tell me if that's wrong.
- **The frontend container has no production build stage.** It runs Vite's dev
  server, which is right locally and wrong for deployment. Worth agreeing
  before the VPS goes up.

## Done, needs nothing from you

`.gitignore` (the service account key was not excluded — it is now, and
nothing sensitive is in git history), `.env.example` (documented a variable
name `config.py` doesn't read, and omitted `BOOTSTRAP_ADMIN_EMAIL`, so a fresh
clone couldn't log in at all), the READMEs, a Podman stack that runs both
services, CI, and VPS deployment docs with database backups and auth alerting.
