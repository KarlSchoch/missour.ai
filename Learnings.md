# Testing and deployment lessons

## Which test answers which question?

- For component changes, run `npm test` in [frontend](frontend/README.md).
- For page layout and navigation, follow the [browser validation guide](planning/FrontendImplementationGuide.md).
- For transcription delivery, duplicate submissions, provider failures and customer charges, run `bash scripts/test-billing.sh`. Nine passing cases cover controlled provider responses.
- For access from the deployment host, follow the [live test guide](planning/YouTubeLiveTests.md#live-browser-test). A local success cannot confirm that YouTube accepts requests from the production worker.

## What the rollout exposed

- **YouTube verification** failed on two videos even with a newer yt-dlp. Check metadata access from the worker before changing caption providers. Supadata can return text while the app still lacks enough public metadata to establish eligibility.
- **Delivery and billing** can finish at different times. If a transcript is available but credits are estimated, [reconcile the original attempt](planning/TranscriptionBillingImplementationNotes.md) using confirmed credits.
- **Worker startup** depends on web health. When web logs show missing Luna rates, [check migration 0027 and effective prices](planning/PricingAdministrationOperations.md#troubleshooting) before editing the database.
