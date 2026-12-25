#!/usr/bin/env bash
# Only run in a fresh disposable Ubuntu test container.
set -euo pipefail
[[ -f /.dockerenv && ! -e /var/lib/missourai-diag ]]
account=missourai-diag
home=/var/lib/$account
keys=$home/.ssh/authorized_keys
if getent passwd "$account"; then exit 1; fi
[[ ! -e /usr/bin/docker ]]
# No host socket. Simulate Docker output on both streams in this test container.
cat > /usr/bin/docker <<'MOCK'
#!/bin/bash
set -eu
case "$1" in
  build) [[ "$(find "$4" -type f | wc -l)" == 6 ]] ;;
  ps)
    [[ "$*" == *"project=sample"* && "$*" == *"service=celery-worker"* ]]
    echo abc123 ;;
  logs)
    echo '2026-01-01T00:00:00.123Z ERROR YouTube processing failed job_id=42 private@example.com' >&2
    echo '2026-01-01T00:00:01.123Z   File "/app/missourai_django/transcription/tasks.py", line 267, in task'
    echo '2026-01-01T00:00:01.123Z ValueError: private-token'
    echo '2026-01-01T00:00:01.123Z "GET /?key=private HTTP/1.1" 500 0'
    echo '2026-01-01T00:00:01.123Z diagnostic_status POST 502 0.045' ;;
  run)
    [[ "$*" == *"missourai-diag-runner:local django" && "$(cat)" == snapshot ]]
    echo "suite received"
    exit 7 ;;
  rm) exit 0 ;;
  *) exit 2 ;;
esac
MOCK
chmod 755 /usr/bin/docker
export DIAGNOSTICS_PROJECT=sample
/usr/sbin/sshd -o ListenAddress=127.0.0.1
for key in old new; do
  ssh-keygen -q -t ed25519 -f "/tmp/$key" -N ''
done
setup() {
  DIAGNOSTICS_ACCESS=enabled DIAGNOSTICS_PUBLIC_KEY="$1" bash server-setup.sh --diagnostics-only
}
remote() {
  ssh -T -o BatchMode=yes -o StrictHostKeyChecking=accept-new -i "/tmp/$1" "$account@127.0.0.1" "$2"
}
setup "$(cat /tmp/old.pub)"
original="$(cat "$keys")"
setup "$(cat /tmp/old.pub)"
[[ "$(cat "$keys")" == "$original" && "$(wc -l < "$keys")" == 1 ]]
if setup "$(cat /tmp/old.pub /tmp/new.pub)"; then exit 1; fi
[[ "$(cat "$keys")" == "$original" ]]
# No systemd in this container. Check the fixed disk report before service failure.
report="$(remote old status || true)"
[[ "$report" == *Filesystem* ]]
for command in 'id' 'status; id' 'youtube abcdefghijk; id' 'youtube https://example.com' \
               'logs rabbitmq' 'logs web --follow' 'test django; id' 'test shell'; do
  result="$(remote old "$command" 2>&1 || true)"
  [[ "$result" == *'Allowed commands:'* ]]
done
report="$(remote old 'logs celery-worker' 2>&1)"
[[ "$report" == *"job_id=42"* && "$report" == *"tasks.py:267"* && "$report" == *ValueError* ]]
[[ "$report" == *"GET 500"* && "$report" != *private* ]]
[[ "$report" == *"POST 502 0.045s"* ]]
if result="$(echo snapshot | remote old 'test django')"; then exit 1; else [[ $? == 7 ]]; fi
[[ "$result" == "suite received" ]]
if runuser -u "$account" -- sudo -n /usr/bin/docker ps; then exit 1; fi
runuser -u "$account" -- "$home/venv/bin/python" -c 'import yt_dlp'
# Replace the worker only inside the disposable container to avoid live requests.
echo 'import sys; assert sys.argv[1] == "metadata" and sys.argv[2] == "https://www.youtube.com/watch?v=abcdefghijk"' > "$home/youtube_worker.py"
remote old 'youtube abcdefghijk'
setup "$(cat /tmp/new.pub)"
if remote old status; then exit 1; else [[ $? == 255 ]]; fi
[[ "$(remote new id 2>&1 || true)" == *'Allowed commands:'* ]]
DIAGNOSTICS_PROJECT='' setup "$(cat /tmp/new.pub)"
[[ ! -e /etc/sudoers.d/missourai-diag ]]
if remote new 'logs celery-worker'; then exit 1; fi
setup "$(cat /tmp/new.pub)"
for iteration in 1 2; do
  DIAGNOSTICS_ACCESS=disabled bash server-setup.sh --diagnostics-only
done
[[ ! -e /etc/sudoers.d/missourai-diag ]]
if remote new status; then exit 1; else [[ $? == 255 ]]; fi
echo 'Diagnostics SSH checks passed.'
