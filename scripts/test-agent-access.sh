#!/usr/bin/env bash
# Build from a dedicated context. Only synthetic keys are created at runtime.
set -euo pipefail
cd "$(dirname "$0")/.."
context="$(mktemp -d)"
trap 'rm -rf -- "$context"' EXIT
utils=missourai_django/transcription/transcription_utils
mkdir -p "$context"/{scripts,frontend,docker} "$context/$utils"
cp pyproject.toml poetry.lock server-setup.sh "$context/"
cp frontend/package{,-lock}.json "$context/frontend/"
cp scripts/{diagnostics.py,diagnostics-host.py,run-tests.sh,setup-agent-client.sh,test-diagnostics.sh} "$context/scripts/"
cp docker/diagnostics.Dockerfile "$context/docker/"
cp "$utils"/{sources,youtube_worker}.py "$context/$utils/"
docker build -t missourai-agent-fixture:local -f - "$context" <<'DOCKER'
FROM ubuntu:24.04
RUN apt-get update && DEBIAN_FRONTEND=noninteractive apt-get install -y --no-install-recommends \
    openssh-server ca-certificates python3-venv sudo && mkdir -p /run/sshd
WORKDIR /repo
COPY pyproject.toml .
RUN python3 -m venv /opt/builder && version="$(python3 -c 'import tomllib; print(tomllib.load(open("pyproject.toml","rb"))["tool"]["poetry"]["dependencies"]["yt-dlp"]["version"])')" && \
    /opt/builder/bin/pip download --dest /opt/packages "yt-dlp[default]==$version"
ENV PIP_NO_INDEX=1 PIP_FIND_LINKS=/opt/packages PIP_QUIET=1
COPY . .
ENTRYPOINT ["bash","scripts/test-diagnostics.sh"]
DOCKER
fixture() {
  docker run --rm --network none --hostname localhost missourai-agent-fixture:local "$@"
}
fixture development
fixture production
fixture production legacy
