# Delivery-based transcription billing

[Current flow diagram](TranscriptionBillingCurrentFlow.md) / [Pricing administration](PricingAdministrationOperations.md) / [Test guide](YouTubeLiveTests.md)

## Gotchas and operator checks

- Eligibility must be verified before transcript retrieval. If direct YouTube
  metadata is blocked, Supadata transcript access alone does not verify that
  the video is eligible. Configure the YouTube Data API key or rely on readable
  public watch-page metadata. See the pricing and deployment guide.
- Direct captions remain free. A gap warning does not trigger paid transcription.
  Supadata is submitted once in auto mode. A provider failure does not start
  OpenAI audio fallback, since that could create a second paid request.
- An asynchronous Supadata estimate is not final usage. The transcript may be
  delivered while billing remains in reconciliation. Check the provider record
  and reconcile the original attempt with confirmed credits. Never guess credits
  or resubmit solely to settle billing.
- A failed database save means the customer owes zero for the attempt, even when
  the provider incurred cost. Inspect provider usage before retrying.
- YouTube audio fallback requires English verification on each real chunk.
  Development mode simulates OpenAI calls but can still spend Supadata credits
  unless the Supadata key is unset.
- Web startup validates model pricing. If Luna tasks report NOT READY, check
  that migration 0027 exists in the deployed checkout and image before editing
  database prices.

## Data ownership and lifecycle

`Transcript` holds the delivered text. `TranscriptionBillingAttempt` links a background job to its transcript and coordinates delivery and billing. Its `usage_events` relation contains the provider-request records; it is not an additional charge.

| Transcript source | Ledger evidence before customer billing |
| --- | --- |
| `creator_captions`, `automatic_captions` | Free direct delivery. Zero provider usage events. |
| `supadata_captions`, `supadata_generated` | Exactly one credit event for the attempt, including when the result is an existing caption track. |
| Uploaded file or YouTube audio fallback | Duration events for submitted audio chunks. Failed and simulated events never contribute a charge. |

For paid work the worker creates a pending event with the applicable pricing
before the request. Confirmed usage moves to `awaiting_delivery` with the
known base cost and no finalized customer charge. Saving the text and marking
the attempt delivered happen in one transaction. A separate transaction
finalizes eligible charges together. No provider call runs in either transaction.

## Supadata credits

The worker requests `mode=auto` once. The application allocates $17 across
3,000 credits, stored as $0.0056666667 per credit. Multiply the confirmed
quantity by this rate, then apply the captured multiplier. At the seeded
4x example rate, one credit costs the customer $0.0226666668 and four cost
$0.0906666672. The rate can be changed independently of file pricing.

A positive integer in a synchronous `x-billable-requests` header is credit
evidence. HTTP 202 returns a job ID and potentially an estimate. Polling
the same job does not resubmit it. A zero polling header cannot confirm the
final amount. For a delivered job with an estimate or missing credits, the
attempt and event require reconciliation. The customer can read the transcript
while the charge remains unfinalized.

1. In **Usage**, filter for `reconciliation_required` and expand the event.
   Match the transcription **attempt ID**, provider request ID when available,
   timestamps and video to the [Supadata dashboard](https://dash.supadata.ai/).
2. Check the final credits consumed. If the request cannot be matched or the
   value is uncertain, leave the charge unresolved. See [Supadata credit tracking](https://docs.supadata.ai/get-transcript).
3. From the production repository root, replace both example values with the
   verified attempt ID and positive whole credit count.

```sh
docker compose exec celery-worker /app/.venv/bin/python manage.py reconcile_transcription_billing --attempt-id 123 --supadata-credits 6
```

The command records dashboard confirmation and finalizes the delivered
attempt using its original rate. It rejects already confirmed credits.
Verify the event is `succeeded` and only one charge appears. Retrying a
video can spend credits again and is unnecessary for billing recovery.

## Chunk and delivery failures

For a three-chunk upload, suppose chunks A and C succeed and chunk B fails permanently. The ledger records the following outcomes.

| Record | Processing/provider outcome | Billing/event status | Customer charge |
| --- | --- | --- | --- |
| Attempt | `failed` | `not_billable` | No separate charge |
| A event | `succeeded` | `not_billable` | 0 |
| B event | `failed` | `failed` | 0 |
| C event | `succeeded` | `not_billable` | 0 |

Known provider costs are retained. Unknown costs remain null, not zero. A failure before pending-event creation has no UsageEvent because no provider request was started. A response-validation failure can initially require reconciliation instead of having a confirmed provider outcome. The failed attempt still prevents customer charges.

Already-running chunks may finish after an attempt is closed. Their nonbillable events can receive late provider evidence but cannot become charges. Finalized successful events remain immutable. A failure of a parent request that is successfully recovered by splitting its audio range does not invalidate delivery; failed requests themselves are not charged. Exhausted fallback and rejected too-short ranges now fail the transcription rather than silently producing partial output.

If billing finalization fails after delivery, the transcript stays available. The attempt becomes `reconciliation_required` where possible; otherwise its durable `delivered` / `pending` state remains discoverable. Charges are rolled back together. A later tagging failure does not revoke transcription delivery or its valid charges.

## Deployment and recovery

Drain existing transcription work, apply migrations, and restart web and Celery together. Do not mix workers running the old immediate-charge lifecycle with the new lifecycle. No historical-event repair or development-data reset is included.

From the repository root:

```powershell
poetry run python missourai_django/manage.py migrate
poetry run python missourai_django/manage.py reconcile_transcription_billing
poetry run python missourai_django/manage.py reconcile_transcription_billing --attempt-id 123
```

The recovery command only finalizes delivered attempts with sufficient stored evidence. It never calls a provider, guesses missing usage, or reprices at current rates. Unresolved evidence produces a nonzero exit and remains flagged for operator review. After verifying/correcting missing evidence through the validated usage service, rerun finalization. There is no new reconciliation permission group or writable admin action; attempts are read-only in admin under `view_all_usage`.

Run this command periodically through your deployment scheduler if automatic recovery is desired; no scheduler configuration is installed by this change.

For an abandoned worker, first verify that the original worker has stopped. Then explicitly close the specific attempt:

```powershell
poetry run python missourai_django/manage.py reconcile_transcription_billing --attempt-id 123 --abandon --reason "Worker terminated; no transcript delivered"
```

This fences later delivery and closes outstanding customer charges as nonbillable. It does not reconstruct lost text or automatically retry transcription. Duplicate Celery task deliveries do not restart paid work. Deliberate transcription retries require a new background job/attempt; automatic chunk reuse and upload retention are not added.

## Reporting

Existing totals still include only `succeeded` events. The new statuses are supported in existing filters, and event details include attempt identity and provider outcome. The transcript page derives processing/failure messages from the attempt rather than storing a progress message as transcript text.

Privileged aggregate base cost still means provider cost associated with finalized charges, not all provider expenditure. Nonbillable provider costs remain inspectable in event details/admin.

## Verification

The [browser tests](YouTubeLiveTests.md) exercise a held save, a failed save
after provider success, asynchronous credit confirmation, duplicate submission,
historical pricing and both source types. The [backend tests](../missourai_django/transcription/tests/test_youtube.py)
also cover duplicate Celery delivery and invalid provider results. Use the
[production checklist](PricingAdministrationOperations.md#deployment-validation)
to validate the deployed database separately.
