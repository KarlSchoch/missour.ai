# Testing transcription and billing

Choose a test based on what you need to verify. Commands below start at the
repository root. The Docker suites build the current checkout and do not
require the production containers to be running.

| Question | Command | External services |
| --- | --- | --- |
| Does the billing workflow work with a real broker? | `bash scripts/test-billing.sh` | Dedicated RabbitMQ, controlled provider responses |
| Can this host retrieve an authorized video? | `bash scripts/test-billing.sh --live VIDEO_ID` | Dedicated RabbitMQ, live YouTube, possible Supadata credits and Google quota |
| Can I run the browser regression locally? | `cd frontend && npm run test:billing` | In-memory broker, controlled providers |
| Are layout and navigation intact? | `npm run test:ui` in `frontend` | Separate desktop and mobile layout suite |
| Can Django retrieve live captions and audio? | `powershell -File .\scripts\test-youtube-live.ps1` | Live YouTube, mocked OpenAI, separate Supadata opt-in |

## DigitalOcean regression run

Use Docker Compose v2. Run one suite at a time on a small server. The first
build installs Chromium and application dependencies. Run:

```bash
bash scripts/test-billing.sh
```

Expect **9 passed**. The worker logs errors in the two intentional failure
cases. Check the final Playwright result and shell exit code.

| Case | What the browser verifies |
| --- | --- |
| Direct captions | The owner sees the text and no paid usage. |
| Blocked metadata | Alternate metadata allows Supadata delivery. Resubmitting the URL reuses one transcript and one credit event. |
| Direct caption failure | Generated text appears with four confirmed credits in the fixture. |
| Delivery held open | A duplicate submission reuses the active job. Usage shows no finalized charge until the save is released. |
| Save failure | The known provider cost remains visible to an operator and the customer owes zero. |
| Provider rejection | The failed event costs the customer zero and the retry action is visible. |
| Asynchronous result | A four-credit estimate stays unbilled. Confirming six actual credits finalizes once. |
| Uploaded WAV | FFmpeg processes one second of audio and the duration rate applies. |
| Pricing change | Previewing and confirming a multiplier change from 4x to 2x affects only the later event. |

The [runner](../scripts/test-billing.sh) creates a unique Compose project.
The [test server](../scripts/billing-test-server.py) runs Django and a Celery
solo worker with temporary SQLite and media directories. The [Compose file](../docker-compose.billing.yml)
publishes no host ports and mounts no production data. The runner removes its
own containers and volumes on exit. Images may remain cached. Test pricing
comes from migrations and does not reflect custom rates in the production DB.

For a local run install Poetry dependencies, FFmpeg and frontend dependencies,
then run `npx playwright install chromium` and `npm run test:billing` from
`frontend`. Port 8766 must be free. The [billing config](../frontend/playwright.billing.config.js)
runs one Chromium worker with retries disabled. Local failure traces are in
`frontend/test-results`. The [layout suite](FrontendImplementationGuide.md)
uses port 8765 and excludes billing specs.

## Live browser test

**This can incur real provider charges.** Prefer a short public English video
you are authorized to process. If Supadata generates the transcript, the
entire duration can consume credits. The example hearing is about two hours.
The script reads `.env` and then `.env.prod`. Both `SUPADATA_API` and
`YOUTUBE_DATA_API_KEY` must be set for this suite.

```bash
bash scripts/test-billing.sh --live R9uABTqAKAE
```

Expect **1 passed** and check which branch ran. The test submits the same
video twice in one disposable database. Every new run starts fresh and can
spend credits again.

- **Free direct captions** confirms delivery and zero events. This run did
  not exercise Supadata.
- **Supadata confirmed credits** verifies one successful event and the charge
  calculated from confirmed credits and the seeded rate and multiplier.
- **Final credits require dashboard confirmation** verifies that delivery
  succeeded while billing remained unresolved. The test never confirms a
  guessed amount or reconciles a production attempt.

OpenAI is mocked in both browser suites. Neither suite checks real Luna
output, production accounts, nginx, TLS or the production worker pool.
For metadata or pricing failures see [deployment troubleshooting](PricingAdministrationOperations.md#troubleshooting).

## Django live integration tests

`scripts/test-youtube-live.ps1` enables `RUN_YOUTUBE_LIVE_TESTS=1` for
the run and restores its previous value. Seven direct retrieval and delivery
cases are available. Some skip without an audio fixture. The eighth case
also requires `RUN_SUPADATA_LIVE_TESTS=1` and real Supadata credentials.
Leave that second flag unset to avoid Supadata requests.

- Set `YOUTUBE_LIVE_AUDIO_URL` in the root `.env` to a short captionless
  video. The historical fixture `https://www.youtube.com/watch?v=93hq0YU3Gqk`
  is an animal clip. It tests media handling with mocked English recognition.
  Recheck caption availability before relying on it.
- `YOUTUBE_LIVE_CAPTION_URL` overrides the caption fixture. The direct
  test defaults to `aircAruvnKk`. The Supadata test defaults to `R9uABTqAKAE`
  and expects an existing English track and one credit.
- The delivery tests intercept broker dispatch and execute the queued task
  arguments synchronously. They exercise Django submission, persistence,
  billing, rendered results and owner access. The Supadata test simulates the
  initial extractor block, then uses live metadata and Supadata.

To run only that paid integration case in a POSIX shell:

```sh
RUN_YOUTUBE_LIVE_TESTS=1 RUN_SUPADATA_LIVE_TESTS=1 poetry run python missourai_django/manage.py test transcription.tests.test_youtube_live_delivery.LiveDeliveryBillingTests.test_live_supadata_delivery_after_block
```

For ordinary backend tests, unset both flags in the shell and root `.env`,
then run `poetry run python missourai_django/manage.py test transcription.tests`
from the repository root. The broader Windows `scripts/test-all.ps1` runs
frontend unit tests, Django with live YouTube enabled, and the layout suite.
Run the billing browser suite separately.
