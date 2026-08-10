#!/usr/bin/env bash
#
# Artemis — alert on failed logins and permission errors.
#
# Reads the backend's access log over a time window and exits non-zero when
# either count crosses its threshold. Designed to be run by a systemd timer:
# systemd mails or logs the output of a failing unit, so a non-zero exit is
# the alert.
#
#   ./check-auth-failures.sh                 # last 10 minutes, default thresholds
#   WINDOW=1h FAILED_LOGIN_THRESHOLD=50 ./check-auth-failures.sh
#   LOG_FILE=/path/to/captured.log ./check-auth-failures.sh   # test against a file
#
# WHAT THIS CAN AND CANNOT SEE
#
# The backend has no structured audit logging (a known gap, see
# backend/README.md), so this parses uvicorn's HTTP access log. That means:
#
#   - It knows an attempt failed. It does NOT know which email was tried.
#   - The client IP is the one uvicorn saw. Behind a reverse proxy that is the
#     proxy's address, not the caller's, unless the proxy sets
#     X-Forwarded-For AND uvicorn runs with --proxy-headers. Even in local
#     Podman it shows the network gateway (10.89.0.x), not the real client.
#   - It cannot distinguish a locked-out account from a wrong password.
#
# So it answers "is something abnormal happening" and not "who is doing it".
# Attribution needs the backend to log auth events itself, with the attempted
# email and the forwarded client IP. That is a Person 1 change; raise it
# rather than trying to work around it here.

set -uo pipefail

WINDOW="${WINDOW:-10m}"
CONTAINER="${CONTAINER:-artemis-backend-1}"
PODMAN="${PODMAN:-podman}"
FAILED_LOGIN_THRESHOLD="${FAILED_LOGIN_THRESHOLD:-10}"
PERMISSION_ERROR_THRESHOLD="${PERMISSION_ERROR_THRESHOLD:-5}"

if [ -n "${LOG_FILE:-}" ]; then
  logs=$(cat "$LOG_FILE")
  source_desc="file $LOG_FILE"
  period="in $LOG_FILE"
else
  period="in the last $WINDOW"
  logs=$("$PODMAN" logs --since "$WINDOW" "$CONTAINER" 2>&1)
  rc=$?
  if [ $rc -ne 0 ]; then
    echo "ERROR: could not read logs from container '$CONTAINER' (exit $rc)."
    echo "Is the stack running? Try: $PODMAN ps"
    exit 2
  fi
  source_desc="container $CONTAINER, last $WINDOW"
fi

# grep -c returns 1 and prints 0 when there are no matches; that is not an
# error here, so the || true keeps set -o pipefail from tripping on it.
count() { printf '%s\n' "$logs" | grep -cE "$1" || true; }

failed_logins=$(count '"POST /auth/login HTTP/1\.1" 401')
forbidden=$(count '" 403 ')
# 401s that are not login attempts: expired, forged or missing bearer tokens.
bad_tokens=$(count '" 401 ' )
bad_tokens=$(( bad_tokens - failed_logins ))
[ "$bad_tokens" -lt 0 ] && bad_tokens=0
permission_errors=$(( forbidden + bad_tokens ))

echo "Artemis auth check — $source_desc"
echo "  failed logins (401 on /auth/login): $failed_logins  (threshold $FAILED_LOGIN_THRESHOLD)"
echo "  rejected tokens (401 elsewhere):    $bad_tokens"
echo "  forbidden (403):                    $forbidden"
echo "  permission errors total:            $permission_errors  (threshold $PERMISSION_ERROR_THRESHOLD)"

status=0

if [ "$failed_logins" -ge "$FAILED_LOGIN_THRESHOLD" ]; then
  echo
  echo "ALERT: $failed_logins failed logins $period."
  echo "Accounts lock after MAX_FAILED_LOGINS attempts, so a spike above the"
  echo "threshold means either many accounts are being tried or one is being"
  echo "hammered past its lockout. Check which with:"
  echo "  $PODMAN exec $CONTAINER python -c \"from database import SessionLocal,User; print([(u.email,u.failed_login_count,u.locked_until) for u in SessionLocal().query(User).all()])\""
  status=1
fi

if [ "$permission_errors" -ge "$PERMISSION_ERROR_THRESHOLD" ]; then
  echo
  echo "ALERT: $permission_errors permission errors $period."
  echo "403s mean a signed-in user reached something they are not entitled to"
  echo "(a viewer hitting an admin route, or a disabled account still holding"
  echo "a valid token — disabling takes effect immediately, but the token"
  echo "stays syntactically valid until it expires)."
  echo "401s away from /auth/login mean forged, expired or malformed tokens."
  status=1
fi

if [ $status -eq 0 ]; then
  echo
  echo "OK — both counts below threshold."
fi

exit $status
