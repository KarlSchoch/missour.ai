# missour.ai frontend

Django serves the page shell. React and Mantine provide the interactive UI,
and Vite builds the assets. Follow the [application setup](../README.md#server-setup)
to start Django, Celery and Vite together. Read the [frontend guide](../planning/FrontendImplementationGuide.md)
before changing shared layouts or updating screenshots.

## Local checks

Install project dependencies from the repository root with Poetry, then
run `npm ci` and `npx playwright install chromium` in this directory.
Run the following npm commands from `frontend`.

| Command | Coverage |
| --- | --- |
| `npm test` | Vitest component and unit tests |
| `npm run build` | Production Vite assets |
| `npm run test:ui` | Desktop and mobile layout checks on port 8765 |
| `npm run test:billing` | Nine Chromium billing cases on port 8766 with a temporary database and controlled providers. Requires FFmpeg. |

The two Playwright configurations select separate specs. For a billing run
with RabbitMQ or a live YouTube check, see the [billing test guide](../planning/YouTubeLiveTests.md).
Live checks can spend provider credits. Keep API keys in the backend environment.
