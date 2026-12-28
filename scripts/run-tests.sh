#!/bin/bash
set -euo pipefail
mkdir /tmp/source
cd /tmp/source
tar --no-same-owner --no-same-permissions -xf -
export OPENAI_API_KEY=test
# Keep dependencies immutable but give Vite a writable cache directory.
mkdir frontend/node_modules
ln -s /opt/deps/node_modules/{*,.bin} frontend/node_modules/
case "$1" in
  django)
    (cd frontend && npm run build)
    cd missourai_django
    label=transcription
    if [[ -f test-label ]]; then label="$(cat test-label)"; fi
    [[ "$label" =~ ^[a-zA-Z_][a-zA-Z_0-9.]*$ ]]
    exec python manage.py test --noinput "$label" ;;
  frontend) cd frontend && exec npm test -- --maxWorkers=1 ;;
  billing) cd frontend && exec npm run test:billing ;;
  # Baselines are gitignored and never uploaded. Keep all geometry assertions.
  ui) cd frontend && exec npm run test:ui -- --ignore-snapshots ;;
  *) exit 2 ;;
esac
