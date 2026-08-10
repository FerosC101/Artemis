# Deploying Artemis to a VPS

Target chosen 2026-08-10: **a VPS**, not Heroku or Cloud Run.

The reason is the database. Artemis stores everything in SQLite, and both
Heroku dynos and Cloud Run instances have ephemeral filesystems — a dyno
restart or a cold start would silently destroy the database. A VPS has a real
disk, so SQLite works exactly as designed. If Artemis ever needs to run behind
more than one process, SQLite's single-writer limit becomes the binding
constraint and the target should be reconsidered together with a move to
Postgres. That is a backend change and Person 1's call.

> **Not yet performed.** No VPS exists for this project, so nothing below has
> been executed end to end. The container stack it builds on *is* verified —
> see README.md. Treat the first deployment as a test, and expect to correct
> this document while doing it.

---

## What you need first

- A VPS running a recent Linux with systemd (Debian 12 or Ubuntu 24.04 are
  fine), 1 GB RAM is enough
- A domain name pointing at it
- Podman installed from the distribution's packages
- **HTTPS is not optional.** Artemis sends bearer tokens in headers and there
  is no token revocation, so a token read off the wire is valid until it
  expires. The backend README lists "no HTTPS" as a known gap; that gap has to
  be closed by the reverse proxy below before anyone but you can reach it.

## 1. A user that is not root

```bash
sudo useradd --create-home --shell /bin/bash artemis
sudo loginctl enable-linger artemis    # lets its services run without a login
sudo mkdir -p /opt/artemis && sudo chown artemis:artemis /opt/artemis
```

`enable-linger` matters: without it, rootless Podman units stop when the user
logs out.

## 2. Get the code and configure it

```bash
sudo -u artemis -i
git clone https://github.com/FerosC101/Artemis.git /opt/artemis
cd /opt/artemis
cp .env.example backend/.env
python3 -c "import secrets; print(secrets.token_hex(32))"   # SECRET_KEY
```

Edit `backend/.env`:

- `SECRET_KEY` — the value you just generated. Changing it later invalidates
  every issued token, which is the closest thing to a revocation switch this
  system has.
- `GOOGLE_CLIENT_ID` — from the Cloud Console
- `BOOTSTRAP_ADMIN_EMAIL` — the first admin, created on an empty database
- `CORS_ORIGINS=https://artemis.example.com` — your real origin only. Delete
  the localhost entries; leaving them in production is a standing invitation.

In the Cloud Console, add `https://artemis.example.com` to the OAuth client's
**Authorized JavaScript origins**.

## 3. Run it

The same `compose.yaml` works, but it is written for development — it
bind-mounts source and runs `--reload` and a Vite dev server. For a VPS,
override those. Create `compose.prod.yaml`:

```yaml
services:
  backend:
    volumes:
      - artemis-db:/data          # no source bind-mount
    command: ["uvicorn", "main:app", "--host", "0.0.0.0", "--port", "8000",
              "--proxy-headers", "--forwarded-allow-ips", "127.0.0.1"]
    restart: always
  frontend:
    volumes: []
    restart: always
```

```bash
podman compose -f compose.yaml -f compose.prod.yaml up --build -d
```

`--proxy-headers` is what makes the access log record the caller's address
instead of the proxy's. The monitoring below is much less useful without it.

> The frontend still runs Vite's dev server. Serving a production build from
> the reverse proxy would be better, but `Containerfile` has no build stage
> yet — it was written for local development. Worth adding before this is
> public; it is frontend-adjacent, so agree it with Person 2.

## 4. Survive a reboot

```bash
cd /opt/artemis
podman generate systemd --new --files --name artemis-backend-1
podman generate systemd --new --files --name artemis-frontend-1
mkdir -p ~/.config/systemd/user && mv container-*.service ~/.config/systemd/user/
systemctl --user daemon-reload
systemctl --user enable --now container-artemis-backend-1 container-artemis-frontend-1
```

On Podman 5 and newer, Quadlet (`~/.config/containers/systemd/*.container`) is
the supported replacement for `generate systemd` and worth using instead if
you are starting fresh.

## 5. TLS and the reverse proxy

Caddy, because it gets certificates without extra steps:

```
artemis.example.com {
    handle /auth/* { reverse_proxy 127.0.0.1:8000 }
    handle /admin/* { reverse_proxy 127.0.0.1:8000 }
    handle /models* { reverse_proxy 127.0.0.1:8000 }
    handle /health { reverse_proxy 127.0.0.1:8000 }
    handle /docs* { reverse_proxy 127.0.0.1:8000 }
    handle { reverse_proxy 127.0.0.1:5173 }
}
```

Then close the container ports to the outside world so nothing bypasses TLS —
bind them to loopback by changing the port mappings to `127.0.0.1:8000:8000`
and `127.0.0.1:5173:5173`, and let the firewall allow only 80 and 443.

Consider not exposing `/docs` publicly. It is a complete, accurate map of
every endpoint including the admin ones.

## 6. Back up the database

Nobody has ever regretted this. `artemis.db` lives on the `artemis-db` volume,
and there are no migrations, so a backup is the only way back from a bad
schema change.

```bash
#!/usr/bin/env bash
# /opt/artemis/ops/backup-db.sh — run daily from a systemd timer
set -euo pipefail
dest="/var/backups/artemis"
mkdir -p "$dest"
# .backup is safe on a live database; copying the file is not.
podman exec artemis-backend-1 \
  sqlite3 /data/artemis.db ".backup '/data/backup.db'"
podman cp artemis-backend-1:/data/backup.db "$dest/artemis-$(date +%F-%H%M).db"
podman exec artemis-backend-1 rm -f /data/backup.db
find "$dest" -name 'artemis-*.db' -mtime +14 -delete
```

Use `sqlite3 .backup`, not `cp`. Copying a SQLite file while it is being
written produces a file that usually opens and is occasionally corrupt, which
is the worst possible failure mode for a backup. `sqlite3` may need installing
in the image, or run it from the host against the volume's mountpoint.

Test a restore before you need one.

## 7. Monitoring

`ops/check-auth-failures.sh` reads the access log and exits non-zero when
failed logins or permission errors cross a threshold. Install the units:

```bash
cp ops/artemis-auth-alert.{service,timer} ~/.config/systemd/user/
systemctl --user daemon-reload
systemctl --user enable --now artemis-auth-alert.timer
systemctl --user list-timers artemis-auth-alert.timer
```

Run it by hand first:

```bash
WINDOW=1h ./ops/check-auth-failures.sh
```

Output goes to the journal either way:

```bash
journalctl --user -u artemis-auth-alert.service --since -1d
```

**Two honest limits.** The script parses uvicorn's HTTP access log, because
the backend has no audit logging of its own. So it can tell you an attempt
failed but not which email was tried, and without `--proxy-headers` every
request appears to come from the proxy. It answers "is something abnormal
happening", not "who is doing it". Real attribution needs the backend to log
auth events with the attempted email and forwarded IP — a Person 1 change,
and the right fix rather than more log parsing.

The thresholds in the `.service` file are guesses. Tune them against a week of
real traffic. An alert that fires constantly gets ignored, and an ignored
alert is worse than none.

To route alerts somewhere other than the journal, add a notify unit:

```ini
# ~/.config/systemd/user/artemis-auth-alert-notify@.service
[Unit]
Description=Send the Artemis auth alert somewhere a human will see it
[Service]
Type=oneshot
ExecStart=/opt/artemis/ops/notify.sh %i
```

`notify.sh` is yours to write — curl to a Slack webhook, an email, whatever
the team actually reads. Deliberately left out: guessing wrong here means
alerts that go nowhere.

## 8. Upgrading

```bash
cd /opt/artemis
git pull
podman compose -f compose.yaml -f compose.prod.yaml up --build -d
```

The database is on a volume, so it survives. **`podman compose down -v`
deletes it** — never use `-v` on this host.

There are no migrations. If a release changes a column, the table is not
altered automatically and the app will fail in ways that look unrelated.
Restore from backup and add Alembic before that happens rather than after.

## Rollback

```bash
git log --oneline -5
git checkout <previous-commit>
podman compose -f compose.yaml -f compose.prod.yaml up --build -d
```

If a schema change is involved, restore the database backup from before the
deploy as well. Copy it onto the volume, do not overwrite a live file:

```bash
systemctl --user stop container-artemis-backend-1
podman cp /var/backups/artemis/artemis-YYYY-MM-DD-HHMM.db \
  artemis-backend-1:/data/artemis.db
systemctl --user start container-artemis-backend-1
```

## Still missing before this is genuinely production-ready

From the backend README's own list, unchanged by deploying: no refresh tokens,
no token revocation, no password reset by email, no rate limiting beyond
per-account lockout, no audit log, no migrations, and SQLite's single writer.
None of these block a small internal rollout. All of them get harder to add
once people depend on the thing.
