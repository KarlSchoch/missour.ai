#!/usr/bin/env bash
# Disposable Ubuntu container only. No published ports, credentials or Docker socket.
set -euo pipefail
trap 'echo "Failure on line $LINENO" >&2' ERR
[[ -f /.dockerenv && ! -e /var/run/docker.sock && ! -e /usr/bin/docker && ! -e /etc/missourai-agent-role ]]
role=${1:?test role}
case "$role" in
  development) account=missourai-dev; alias=missour-dev; opposite=production; other=missourai-diag ;;
  production) account=missourai-diag; alias=missour-prod-diagnostics; opposite=development; other=missourai-dev ;;
  *) exit 2 ;;
esac
fail() { echo "FAIL $*" >&2; exit 1; }
deny() { if "$@" >/tmp/denied 2>&1; then fail "unexpected success $1"; fi; }
home=/var/lib/$account
policy=/etc/sudoers.d/$account
keys=$home/.ssh/authorized_keys
dir=/home/client/.ssh/missourai
client() { runuser -u client -- env HOME=/home/client SSH_AUTH_SOCK=/tmp/decoy.sock "$@"; }
remote() { client ssh -F "$dir/config" "$alias" "$@"; }
setup() { AGENT_ROLE="$1" AGENT_ACCESS=enabled AGENT_PUBLIC_KEY="$2" bash server-setup.sh --agent-only; }
disable() { AGENT_ROLE="$role" AGENT_ACCESS=disabled bash server-setup.sh --agent-only; }

useradd -m client
useradd -m fixtureadmin
chmod 700 /home/fixtureadmin
ssh-keygen -q -t ed25519 -N '' -f /home/fixtureadmin/recovery
ssh-keygen -q -t ed25519 -N '' -f /tmp/unrelated
ssh-keygen -q -t ed25519 -N '' -f /tmp/rotate
install -d -m 755 /home/fixtureadmin/.ssh
install -m 644 /home/fixtureadmin/recovery.pub /home/fixtureadmin/.ssh/authorized_keys
ssh-keygen -q -t ed25519 -N '' -f /tmp/fixture-host
/usr/sbin/sshd -h /tmp/fixture-host -o ListenAddress=127.0.0.1
fixtureadmin() {
  ssh -o BatchMode=yes -o StrictHostKeyChecking=accept-new -i /home/fixtureadmin/recovery fixtureadmin@127.0.0.1 id -un | grep -qx fixtureadmin
}
fixtureadmin
# The client has an active agent loaded with an unrelated synthetic key.
client ssh-agent -a /tmp/decoy.sock >/dev/null
client ssh-add - < /tmp/unrelated
client ssh-add -l >/dev/null
deny client test -r /home/fixtureadmin/recovery
runuser -u fixtureadmin -- ssh-agent -a /home/fixtureadmin/admin.sock >/dev/null
runuser -u fixtureadmin -- env SSH_AUTH_SOCK=/home/fixtureadmin/admin.sock ssh-add - < /home/fixtureadmin/recovery
deny client env SSH_AUTH_SOCK=/home/fixtureadmin/admin.sock ssh-add -l
host=/tmp/fixture-host.pub
if [[ "$role" == production ]]; then
  args=(localhost /tmp/unrelated.pub 127.0.0.1 "$host")
else
  args=(127.0.0.1 "$host" localhost /tmp/unrelated.pub)
fi
client bash scripts/setup-agent-client.sh "${args[@]}"
pub="$(cat "$dir/$role.pub")"
client bash scripts/setup-agent-client.sh "${args[@]}"
[[ "$pub" == "$(cat "$dir/$role.pub")" ]]
deny client bash scripts/setup-agent-client.sh 127.0.0.1 "$host" localhost "$host"
for pair in missour-dev:development missour-prod-diagnostics:production; do
  settings="$(client ssh -G -F "$dir/config" "${pair%:*}")"
  grep -q "identityfile ~/.ssh/missourai/${pair#*:}" <<< "$settings"
  grep -qx 'identityagent none' <<< "$settings"
  grep -qx 'stricthostkeychecking true' <<< "$settings"
done
deny setup "" "$pub"
deny setup invalid "$pub"
deny setup "$role" "ssh-ed25519 invalid"
deny env DIAGNOSTICS_ACCESS=enabled bash server-setup.sh --diagnostics-only
[[ ! -e "$home" ]]
if [[ "$role" == development ]]; then
  cat > /usr/bin/docker <<'MOCK'
#!/bin/bash
set -eu
case "$1" in
  build) [[ "$(find "$4" -type f | wc -l)" == 6 ]] ;;
  run)
    [[ "$*" == *"--network=none"* && "$*" == *"missourai-dev-runner:local django" ]]
    [[ "$(cat)" == snapshot ]]
    echo 'fixture received'
    exit 7 ;;
  rm) exit 0 ;;
  *) exit 2 ;;
esac
MOCK
  chmod 755 /usr/bin/docker
elif [[ "${2:-}" == legacy ]]; then
  # Reproduce the earlier account layout and combined helper grant.
  useradd --system --user-group --no-create-home --home-dir "$home" --shell "$home/diagnostics.py" "$account"
  install -d -m 755 "$home/.ssh"
  touch "$home/host" "$home/project"
  echo "$account ALL=(root) NOPASSWD: $home/host test django" > "$policy"
  chmod 440 "$policy"
  deny setup development "$pub"
fi
setup "$role" "$pub"
setup "$role" "$pub"
[[ "$(wc -l < "$keys")" == 1 && "$(id -nG "$account")" == "$account" ]]
[[ "$(stat -c '%u:%a' "$keys")" == 0:644 && "$(stat -c '%u:%a' "$home/diagnostics.py")" == 0:755 ]]
deny runuser -u "$account" -- test -w "$keys"
deny runuser -u "$account" -- sudo -n /usr/bin/id
deny setup "$opposite" "$pub"
deny setup "$role" "$pub"$'\n'"$pub"
deny setup "$role" "ssh-ed25519 $(printf 'A%.0s' {1..68})"
[[ ! -e "/var/lib/$other" ]]
for cmd in '' 'id' 'status; id' 'test django; id' 'logs web' 'scp -t /tmp/x' 'youtube https://example.com'; do
  deny remote "$cmd"
  grep -Eq 'Development requires|Allowed commands' /tmp/denied
done
deny client timeout 8 ssh -F "$dir/config" -o ClearAllForwardings=no -o ExitOnForwardFailure=yes -N -R 0:localhost:22 "$alias"
grep -qi 'remote port forwarding failed' /tmp/denied
wrong=missour-dev
if [[ "$role" == development ]]; then wrong=missour-prod-diagnostics; fi
deny client ssh -F "$dir/config" -o "HostKeyAlias=$wrong" "$alias" status
grep -q 'Host key verification failed' /tmp/denied
deny client ssh -F "$dir/config" -o "IdentityFile=$dir/$opposite" -o IdentitiesOnly=yes -o IdentityAgent=none -o "UserKnownHostsFile=$dir/known_hosts" -o "HostKeyAlias=$alias" "$account@127.0.0.1" id
grep -q 'Permission denied' /tmp/denied
if [[ "$role" == production ]]; then
  [[ ! -e "$policy" && ! -e "$home/host" && ! -e "$home/project" ]]
  # This fixture has no systemd. Check the disk report before service status fails.
  report="$(remote status 2>/tmp/service-status || true)"
  [[ "$report" == *Filesystem* ]]
  deny remote 'test django' < server-setup.sh
  grep -q 'Allowed commands' /tmp/denied
  echo 'import sys; assert sys.argv[1:3] == ["metadata","https://www.youtube.com/watch?v=abcdefghijk"]' > "$home/youtube_worker.py"
  remote 'youtube abcdefghijk'
else
  deny remote 'youtube abcdefghijk'
  deny runuser -u "$account" -- sudo -n /usr/bin/docker ps
  [[ "$(wc -l < "$policy")" == 4 ]]
  if result="$(echo snapshot | remote 'test django')"; then fail "lost suite failure"; else [[ $? == 7 ]]; fi
  [[ "$result" == 'fixture received' ]]
fi
setup "$role" "$(cat /tmp/rotate.pub)"
deny remote id
grep -q 'Permission denied' /tmp/denied
rotated() { ssh -F /dev/null -o BatchMode=yes -i /tmp/rotate "$account@127.0.0.1" id; }
deny rotated
grep -Eq 'Development requires|Allowed commands' /tmp/denied
disable
disable
deny rotated
grep -q 'Permission denied' /tmp/denied
[[ ! -e "$keys" && ! -e "$policy" ]]
fixtureadmin
echo "PASS $role ${2:-fresh}"
