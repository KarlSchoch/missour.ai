# Pricing administration and rollout controls

## Runtime pricing

Open **Usage** at `/transcription/usage/`. Pricing managers can select
**Pricing Administration**. The active configuration should show two
transcription rows when Supadata is enabled. Both use the same task key.

| Task | Provider and model | Seeded USD base rate |
| --- | --- | --- |
| Transcription, uploaded file | OpenAI `gpt-transcribe` | $0.0045 per submitted minute |
| Transcription, YouTube fallback | Supadata `supadata-youtube` | $0.0056666667 per confirmed credit |
| Summary | OpenAI `gpt-6-luna` | $0.10 input, $0.01 cached input, $0.50 output per million tokens |
| Tagging | OpenAI `gpt-6-luna` | Same model price as summary, independent multiplier |

These are application defaults. Inspect the effective records for actual
customer rates. A base price times the task multiplier determines the
charge. Direct YouTube captions create no paid event. When Supadata is
disabled, the OpenAI duration rate also applies to YouTube audio fallback.

The Luna calculator subtracts cached tokens from total input before applying
the three rates. For 10,000 input tokens including 2,000 cached, plus 1,000
output tokens, the base cost is $0.00132. At 4x the charge is $0.00528.
Separate cache-write and long-context premiums are outside this calculator.
See [OpenAI's Luna pricing](https://developers.openai.com/api/docs/models/gpt-6-luna).

To change only the YouTube markup, choose **Task multiplier**, **transcription**
and **supadata-youtube**. Choose an activation time, preview the customer
price per credit, then confirm. To change the credit cost itself, supersede
the model price using **Supadata YouTube (per credit)**. Changing the
OpenAI file multiplier later has no effect on the Supadata multiplier.

## Permissions and UI

- `view_all_usage` permits pricing-history reads and readiness checks.
- `manage_usage_pricing` permits previewing and confirming price creation/supersession and readiness checks. It does not grant pricing-history or cross-user usage access. Managers can select compatible models in the preview without browsing historical records.
- Users with both permissions can browse all historical/scheduled rates and use the per-record Supersede buttons.
- Existing Django-admin pricing additions remain supported and share the API's write lock. Updates and deletions remain disabled there.

Every API mutation requires a preview followed by explicit confirmation. The preview shows the new record and every existing record to close. It expires after 15 minutes, belongs to the requesting user, and becomes invalid if pricing or configured models change. Confirmation revalidates all rules. Rates and multipliers are transferred as decimal strings, not rounded JavaScript amounts.

## API contract

Use the existing `/api/usage/model-prices/` and `/api/usage/task-pricing/` URLs:

- GET: paginated history; requires reporting permission.
- POST with pricing fields: validate and preview; no persistent changes.
- POST with only `{"confirmation_token": "<token returned by preview>"}`: confirm and create; returns HTTP 201.
- PATCH, PUT, DELETE: not supported.

Both POST operations require pricing-management permission and normal session CSRF protection.

Common fields: `effective_from` (timezone-aware timestamp), optional `effective_to`, and `activate_now` (default false). The backend automatically identifies the pricing record applicable at the activation timestamp. An internal `selected_supersedes` value is accepted only when resolving a selection requested by the preview API; administrators do not enter record IDs in the normal form. Immediate activation uses the exact timestamp shown in the preview and requires a configured model/task combination. Otherwise, a future effective timestamp is required. The UI labels its date inputs as UTC.

Model fields include `provider`, `model_name`, `billing_unit` and USD
`currency`. Select the rates for that unit only.

| Provider | Unit | Rate fields |
| --- | --- | --- |
| `openai` | `text_tokens` | `input_rate_per_million`, `cached_input_rate_per_million`, `output_rate_per_million` |
| `openai` | `audio_duration` | `rate_per_minute` |
| `supadata` | `credits` | `rate_per_credit` for `supadata-youtube` |

Task fields are `task_type`, `model_name` and `multiplier`. The backend
resolves the applicable model price and signs its ID into the preview token.

`GET /api/usage/pricing-model-options/?task_type=transcription` returns
OpenAI duration and Supadata credit choices. Summary and tagging use text
tokens. An optional `at` timestamp selects the effective instant. The API
reports conflicting periods separately. This endpoint requires pricing
management permission.

`GET /api/usage/pricing-readiness/` returns one row per configured
task/model pair. Supadata is checked when `SUPADATA_API` is nonempty.
Readiness checks database pricing. It does not contact providers or check key access.

## Supersession

Supersede an open-ended record in the same scope using a later start. Closing the old period and creating the replacement is atomic. The sole permitted modification to a used price is closing its effective end without excluding recorded usage; rates, multipliers, and historical usage amounts are not rewritten.

Model-price supersession also closes linked task-pricing periods that cross the boundary and atomically carries their multipliers forward to the replacement model price. The preview lists both the closures and replacement task-pricing records. Conflicting scheduled task records or immutable existing ends cause the entire operation to fail and roll back. Task-pricing supersession is independent and retains its model-price ID.

Preview validation temporarily exercises closures inside a transaction and rolls them back; no new price or permanent closure is saved. Confirmed writes and Django-admin additions share a singleton `PricingWriteLock`, including when no price yet exists in the target scope. Runtime preflight remains mandatory.

## Operational model/rate change

Prefer a future UTC activation boundary so all related records can be prepared before traffic reaches it:

1. Add the future ModelPrice. For a rate change to the same model, supersede the old open-ended price. For a different model name, add a new price without superseding an unrelated model's history.
2. For a new model, add TaskPricing for every applicable task at the same boundary. When superseding a price, review the automatically carried multipliers before adding records. Summary and tagging may share a model but need separate task-pricing records.
3. Run `validate_usage_pricing --at <future timestamp>` with the **intended model environment variables** to validate readiness at that time. Without overrides the command checks the currently configured models.
4. Update `TRANSCRIPTION_MODEL`, `SUMMARY_MODEL`, or `TAGGING_MODEL` in the appropriate runtime environment file.
5. At the effective time, drain old work and restart/recreate web and Celery together with matching configuration. Environment changes require container recreation, not merely a process restart.
6. Confirm the readiness display and inspect a representative successful job.
7. Monitor pending/reconciliation records after deployment, including delivered transcription attempts awaiting billing finalization.

Immediate supersession carries applicable task multipliers forward atomically, so it does not create a task-pricing gap. It can still be rejected if usage was recorded after the preview's proposed boundary or if scheduled/overlapping pricing makes the target ambiguous. Preview again or choose a future boundary; never backdate charges to force a change through.

## Deployment validation

From the repository root on the deployment host, verify that the checkout
contains both rate migrations. The active environment files are ignored by
Git. Changes to example files do not update an existing server.

```sh
git ls-files --error-unmatch missourai_django/transcription/migrations/0026_supadata_credit_pricing.py missourai_django/transcription/migrations/0027_luna_text_pricing.py
grep -E '^(TRANSCRIPTION_MODEL|SUMMARY_MODEL|TAGGING_MODEL)=' .env.prod
```

Use `TRANSCRIPTION_MODEL=gpt-transcribe`, `SUMMARY_MODEL=gpt-6-luna` and
`TAGGING_MODEL=gpt-6-luna` for the defaults above. Compose loads `.env`
then `.env.prod`. Keep `OPENAI_API_KEY`, `SUPADATA_API` and
`YOUTUBE_DATA_API_KEY` out of Git and logs. See the [test guide](YouTubeLiveTests.md)
for isolated tests before rollout.

Drain active work and back up SQLite and media before migrations. If running
containers still accept jobs, pause submissions during the update. From a
stopped stack, start all services and check the result.

```sh
docker compose up -d --build
docker compose ps -a
docker compose logs --tail=100 web celery-worker
docker compose exec web /app/.venv/bin/python manage.py validate_usage_pricing
```

Both production processes run migrations and pricing validation at startup.
Celery waits for healthy web and RabbitMQ services. Development runs migrations
without the pricing check. Recreate containers when changing environment files.
For a running stack with dependencies already healthy, rebuild web and the
worker together with `docker compose up -d --build web celery-worker`.

| Migration | What changes |
| --- | --- |
| `0024_youtube_sources` | YouTube source and delivery fields |
| `0025_supadata_captions` | Supadata caption source label |
| `0026_supadata_credit_pricing` | Credit unit, usage quantity, generated source and Supadata rate. Copies the active file multiplier once, defaulting to 4x. |
| `0027_luna_text_pricing` | Standard Luna rates. Copies the active GPT-4.1 Mini multiplier separately for each task, defaulting to 4x where missing. Preserves existing applicable Luna task prices. |

Historical charges stay linked to the prices used for their requests.
Validation checks field values, overlaps, USD and readiness at the requested
instant. For a planned change, use `validate_usage_pricing --at` with the
actual UTC timestamp and intended model settings. A successful check today
cannot guarantee future coverage.

## Troubleshooting

**Web fails to start and Celery reports a dependency failure.** Inspect
`docker compose logs --tail=200 web` first. If startup stops after
`0026` and both Luna tasks say `NOT READY`, compare the checkout with
the migrations bundled in the web image. These commands bypass the failing
entrypoint for diagnosis only.

```sh
docker compose run --rm --no-deps --entrypoint /app/.venv/bin/python web manage.py showmigrations transcription
docker compose run --rm --no-deps --entrypoint /app/.venv/bin/python web manage.py validate_usage_pricing
```

- **No 0027 listed.** Check that the migration was committed and pulled
  onto the server. Rebuild the images from that checkout. Running
  `makemigrations` on the server cannot reconstruct the pricing seed.
- **0027 listed but unchecked.** Inspect migration errors and restart with
  the normal entrypoint after fixing them. A conflicting active Luna rate
  requires an operator to review the existing price.
- **0027 checked but a task still fails.** Check the exact model ID in the
  running environment, effective UTC intervals and both task multipliers.
  Preserve the ledger. Do not fake migrations or disable validation.

**YouTube requires verification or the public page cannot be verified.**
Check the worker configuration without printing credentials.

```sh
docker compose exec celery-worker /app/.venv/bin/python -c "import os; print({k: bool(os.getenv(k, '').strip()) for k in ('SUPADATA_API', 'YOUTUBE_DATA_API_KEY')})"
```

The metadata fallback needs Supadata enabled. With the Google key configured,
check YouTube Data API v3 enablement, quota and any worker egress IP
restriction. Without that key, the fallback depends on readable watch-page
metadata. A verification failure stops before the Supadata transcript request.
To check the worker's public IPv4 address without installing curl, run
this optional lookup. It sends a request from the worker to api.ipify.org.

```sh
docker compose exec celery-worker /app/.venv/bin/python -c "from urllib.request import urlopen; print(urlopen('https://api.ipify.org', timeout=10).read().decode())"
```

Use the [live browser test](YouTubeLiveTests.md#live-browser-test) to check
the actual host. Use [billing recovery](TranscriptionBillingImplementationNotes.md)
for a delivered transcript with an outstanding charge.
