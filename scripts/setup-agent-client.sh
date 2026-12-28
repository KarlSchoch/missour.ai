#!/usr/bin/env bash
# Run in the isolated Linux client as its unprivileged operator.
set -euo pipefail
umask 077
if [[ $EUID == 0 || $# != 4 ]]; then
  echo "Run as the isolated client user: $0 DEV_HOST DEV_HOST_PUB PROD_HOST PROD_HOST_PUB" >&2
  exit 2
fi
[[ "$1" != "$3" ]] || { echo "Use different hosts." >&2; exit 1; }
for host in "$1" "$3"; do
  [[ "$host" =~ ^[a-zA-Z0-9][a-zA-Z0-9.-]*$ ]] || exit 2
done

# Only operator-verified host public keys. No network discovery or trust on first use.
host_key() {
  local kind data comment
  read -r kind data comment < "$1" || return 1
  [[ "$kind" == ssh-ed25519 && "$data" =~ ^[A-Za-z0-9+/]{68}$ ]] || return 1
  printf '%s %s\n' "$kind" "$data" | ssh-keygen -lf - >/dev/null || return 1
  printf '%s %s\n' "$kind" "$data"
}
dev="$(host_key "$2")"
prod="$(host_key "$4")"
[[ "$dev" != "$prod" ]] || { echo "Host keys must differ." >&2; exit 1; }
root="$HOME/.ssh/missourai"
[[ ! -L "$HOME/.ssh" && ! -L "$root" ]]
mkdir -p "$root"
chmod 700 "$root"
if git -C "$root" rev-parse --is-inside-work-tree >/dev/null 2>&1; then
  echo "Client keys must be outside Git." >&2
  exit 1
fi
cd "$root"
exec 9>.lock
flock 9
tmp="$(mktemp -d)"
trap 'rm -rf -- "$tmp"' EXIT
printf 'missour-dev %s\nmissour-prod-diagnostics %s\n' "$dev" "$prod" > "$tmp/known_hosts"
if [[ -e known_hosts ]] && ! cmp -s known_hosts "$tmp/known_hosts"; then
  echo "Host keys changed. Verify both independently before replacing the pin file." >&2
  exit 1
fi
for role in development production; do
  if [[ ! -e "$role" && ! -e "$role.pub" ]]; then
    ssh-keygen -q -t ed25519 -C "missour-$role" -N '' -f "$role"
  fi
  [[ -f "$role" && ! -L "$role" && -f "$role.pub" && ! -L "$role.pub" ]]
  chmod 600 "$role"
  [[ "$(ssh-keygen -y -P '' -f "$role" | cut -d' ' -f1-2)" == "$(cut -d' ' -f1-2 "$role.pub")" ]]
done
[[ "$(cut -d' ' -f2 development.pub)" != "$(cut -d' ' -f2 production.pub)" ]]
cat > "$tmp/config" <<EOF
Host missour-dev
    HostName $1
    HostKeyAlias missour-dev
    User missourai-dev
    IdentityFile ~/.ssh/missourai/development
Host missour-prod-diagnostics
    HostName $3
    HostKeyAlias missour-prod-diagnostics
    User missourai-diag
    IdentityFile ~/.ssh/missourai/production
Host *
    IdentitiesOnly yes
    IdentityAgent none
    BatchMode yes
    StrictHostKeyChecking yes
    UpdateHostKeys no
    UserKnownHostsFile ~/.ssh/missourai/known_hosts
    GlobalKnownHostsFile /dev/null
    ForwardAgent no
    ForwardX11 no
    ClearAllForwardings yes
    RequestTTY no
    ConnectTimeout 10
EOF
mv -fT "$tmp/known_hosts" known_hosts
mv -fT "$tmp/config" config
echo "Prepared dedicated client identities in $root"
