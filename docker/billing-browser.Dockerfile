FROM node:22-bookworm-slim
WORKDIR /test
COPY frontend/package*.json ./
RUN npm ci && npx playwright install --with-deps --only-shell chromium
COPY frontend/playwright.billing.config.js ./
COPY frontend/e2e/billing ./e2e/billing
CMD ["npm", "run", "test:billing"]
