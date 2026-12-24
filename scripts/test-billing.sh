#!/usr/bin/env bash
# Run from an isolated Compose project, even on the production host.
set -euo pipefail
cd "$(dirname "$0")/.."
export BILLING_LIVE=0 BILLING_VIDEO_ID=
env_args=()
if [[ $# -eq 2 && $1 == --live && $2 =~ ^[A-Za-z0-9_-]{11}$ ]]; then
    export BILLING_LIVE=1 BILLING_VIDEO_ID="$2"
    env_args=(--env-file .env --env-file .env.prod)
    echo "Live provider requests enabled. Supadata may bill for the entire video."
elif [[ $# -ne 0 ]]; then
    echo "Usage: bash scripts/test-billing.sh [--live VIDEO_ID]" >&2
    exit 2
else
    export SUPADATA_API= YOUTUBE_DATA_API_KEY=
fi
project="missour-billing-e2e-$$"
compose() {
    docker compose "${env_args[@]}" -p "$project" -f docker-compose.billing.yml "$@"
}
trap 'compose down --volumes' EXIT
compose up --build --exit-code-from browser --abort-on-container-exit
