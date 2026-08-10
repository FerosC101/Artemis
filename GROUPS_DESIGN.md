# Google Groups — design decisions

Decided 2026-08-10. Person 3 holds design authority for this change.

**Chosen model: group membership gates login.** Group membership decides both
whether you can sign in and what role you get. This replaces the manual
provisioning gate for Google sign-ins.

Confirmed inputs: GCash runs Google Workspace (not Microsoft 365), managed
work accounts on the corporate domain exist, and every Artemis user will be on
that same domain.

---

## D1 — Two gates, cheapest first: domain, then groups

Google ID tokens issued to Workspace accounts carry an `hd` (hosted domain)
claim. Artemis checks `hd == GOOGLE_WORKSPACE_DOMAIN` before it makes any
Admin Directory API call.

This is worth doing even though groups are the real authority:

- It costs nothing. No service account, no delegation, no network call.
- It can be verified the moment a work account exists, long before anyone
  authorizes domain-wide delegation.
- It fails safe in the direction that matters. If the Groups API is
  unreachable, the domain check has already refused everyone outside GCash,
  so an outage can never widen access — only narrow it.

`hd` is only present on Workspace accounts. A personal Gmail has no `hd`
claim at all, so the check rejects `@gmail.com` without special-casing.

## D2 — No matching group means no access

`assign_role_from_groups()` previously returned `"viewer"` when nothing
matched. That is what armed the admin-demotion bug. It now returns `None`,
and `None` means 403 — not a quiet downgrade.

If groups decide access, "in no relevant group" has to mean "not allowed in".
Anything else invents permission that nobody granted.

## D3 — Accounts are created on first successful login

Manual provisioning was the old gate. With groups gating login it becomes
busywork: an admin would have to add a row for someone the directory already
authorizes. So a `users` row is created automatically on the first login that
passes both gates.

This is the change that makes the pivot worth doing. It is also what delivers
offboarding: remove someone from the group and their next login is refused.

**Password login is unaffected and is now a deliberate break-glass path.** It
does not consult groups. Only an admin can set a password, there is no public
signup, and it is the way back in if Google is unreachable. Its role still
comes from the `users` table.

## D4 — A Groups API failure fails closed, loudly

The old code caught every exception and returned `[]`, which under this design
would mean "no groups, therefore no access, therefore locked out" — with a
printed warning as the only clue. Now a lookup failure raises and the endpoint
returns **503**, so the message says the directory is unreachable rather than
implying the user was denied.

**Break-glass:** `BOOTSTRAP_ADMIN_EMAIL` is always allowed in and always gets
`admin`, regardless of groups. Without it, one mistyped group name locks
everybody out permanently, including the only person who could fix the group
names. Keep that address on an account that can also hold a password.

## D5 — The last admin cannot be demoted by a group change

Group membership may set a role on every login, but never to `viewer` if that
would leave the platform with zero admins. This is the same protection
`PATCH /admin/users/{id}` already has, which the login path never had.

## Still unverified

Everything that talks to Google. There is no Workspace domain available to
this project yet and domain-wide delegation has not been authorized, so no
call to the Admin Directory API has ever succeeded. The logic is covered by
tests with mocked payloads; the integration is not covered at all.

`GOOGLE_GROUPS_ENABLED` stays `false` until someone with Workspace super-admin
rights completes step 5 of `SETUP_GOOGLE_GROUPS.md`. The prerequisites are
listed in `GROUPS_BLOCKERS.md`.
