# Google Groups — what is done, and what still blocks turning it on

**Status as of 2026-08-10: implemented, tested against mocked payloads, never
run against Google. `GOOGLE_GROUPS_ENABLED` stays `false`.**

The five code defects this document used to list are fixed. What remains is
not code — it is two things only somebody at GCash with Workspace
administrator rights can do, and the verification that becomes possible once
they have.

Design and rationale: [GROUPS_DESIGN.md](GROUPS_DESIGN.md).
Setup steps: [SETUP_GOOGLE_GROUPS.md](SETUP_GOOGLE_GROUPS.md).

---

## The admin lockout is defused

An earlier version of this document warned that fixing the argument-count bug
in the Google login handler on its own would demote every administrator to
`viewer` on next login, with no way back through the API.

**That is no longer true, and the warning no longer applies.** Two changes
closed it:

- `assign_role_from_groups()` returns `None` when no group matches, instead of
  defaulting to `"viewer"`. `None` means the login is refused. Nothing invents
  a role that nobody granted.
- `_apply_group_role()` in `auth.py` refuses to demote the last remaining
  enabled administrator, the same protection `PATCH /admin/users/{id}` always
  had and the login path never did.

Both are covered by tests. The last-admin guard was mutation-tested: with the
guard disabled the test fails, so it is checking behaviour rather than passing
by accident.

## What was wrong, and what it is now

| Was | Now |
|---|---|
| `main.py` called `assign_role_from_groups(groups)` against a two-argument signature — a `TypeError` swallowed by a bare `except` | Handler rewritten; the call site is correct and the group path is explicit |
| `fetch_user_groups()` caught every exception and returned `[]`, so an outage was indistinguishable from "no groups" | Raises `GroupsUnavailable`; the endpoint returns **503** with a message saying the directory could not be reached |
| Service account credentials built without `.with_subject()`, so the Admin Directory API returns 403 even inside a domain | Impersonates `GOOGLE_ADMIN_SUBJECT`; refuses to start a lookup if that is unset, rather than failing later with a bare 403 |
| Requested only `admin.directory.group.member.readonly`, the wrong scope for `groups().list(userKey=...)` | Requests `admin.directory.group.readonly` as well |
| `auth.py` refused to touch `role` while `main.py` overwrote it from groups, a few lines apart | Settled: group membership is authoritative for Google sign-ins. See GROUPS_DESIGN.md |

## What still blocks enabling it

Neither of these is something the Artemis team can do alone.

- [ ] **A Workspace super-admin authorizes domain-wide delegation.** Admin
      console → Security → API Controls → Domain-wide delegation, using the
      `client_id` from the service account's JSON key, with both scopes above.
      This is step 5 of `SETUP_GOOGLE_GROUPS.md`. It is one action and takes a
      few minutes, but only a super-admin can perform it.
- [ ] **Someone supplies the impersonation address** for
      `GOOGLE_ADMIN_SUBJECT`, and creates the groups named in
      `REQUIRED_ADMIN_GROUPS` and `REQUIRED_VIEWER_GROUPS`.

Then, and only then:

- [ ] **Verify against the real API.** Everything that talks to Google is
      untested. The logic is covered; the integration is not covered at all.
      Enable it for one account first and confirm `/auth/me` returns real
      group addresses.
- [ ] **Fill in the `CONTRACT.md` §0 date** for the Workspace swap. Confirmed
      as coming; still blank.

## Two traps that remain

**Turning the flag on before delegation is authorized denies every Google
sign-in.** The lookup fails, and a failed lookup is deliberately treated as a
refusal rather than as "no groups". You get a 503, not a silent downgrade —
but nobody gets in through Google. Password login still works.

**`BOOTSTRAP_ADMIN_EMAIL` must be inside the Workspace domain** once
`GOOGLE_WORKSPACE_DOMAIN` is set. The bootstrap admin is created without a
password, so Google is its only way in, and the domain check rejects any
account without a matching `hd` claim — before the group break-glass applies.
Point it at a personal address and that account can never sign in by either
method. The backend prints a warning at startup if this is misconfigured.

## If administrators do get stranded

Recovery is a direct database edit, because there is no public signup and no
admin left to promote anyone.

```bash
podman exec -it artemis-backend-1 python
```

```python
from database import SessionLocal, User
db = SessionLocal()
u = db.query(User).filter_by(email="you@gcash.com").one()
u.role = "admin"
db.commit()
```

If Google itself is the problem, set a password on that account as well —
password login bypasses Groups by design, and is the intended way back in.
