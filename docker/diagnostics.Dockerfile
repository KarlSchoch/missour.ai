# Built by an administrator from dependency manifests only. Source arrives on stdin.
FROM node:22-bookworm-slim AS node
FROM python:3.12-slim-bookworm
COPY --from=node /usr/local/ /usr/local/
RUN apt-get update && apt-get install -y --no-install-recommends ffmpeg build-essential \
    && pip install --no-cache-dir poetry==2.2.1
WORKDIR /opt/deps
ENV PLAYWRIGHT_BROWSERS_PATH=/opt/browsers
COPY package.json package-lock.json ./
RUN npm ci && npx playwright install --with-deps --only-shell chromium \
    && rm -rf /var/lib/apt/lists/* /root/.npm
COPY pyproject.toml poetry.lock ./
RUN python -m venv /opt/venv && VIRTUAL_ENV=/opt/venv poetry install --only main --no-root \
    && rm -rf /root/.cache
ENV PATH="/opt/venv/bin:$PATH" VIRTUAL_ENV=/opt/venv HOME=/tmp \
    MODEL_ENV=test DEBUG=True PYTHONDONTWRITEBYTECODE=1
COPY run-tests.sh /opt/run-tests.sh
USER 10001:10001
WORKDIR /tmp
ENTRYPOINT ["/usr/bin/timeout", "-k", "5", "890", "/bin/bash", "/opt/run-tests.sh"]
