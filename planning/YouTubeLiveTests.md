# Live YouTube integration tests

Run frontend component, backend (including live YouTube), and browser UI suites from
the repository root:

```powershell
powershell -NoProfile -ExecutionPolicy Bypass -File .\scripts\test-all.ps1
```

Later suites still run if an earlier suite reports test failures; the command
exits nonzero if any suite fails. Dependencies must already be installed,
including Playwright Chromium (`npx.cmd playwright install chromium` from
`frontend`). See [the frontend guide](FrontendImplementationGuide.md) for browser
setup, screenshot review and coverage limits. The live fixture variables
below must be configured in the root `.env`.

Run all seven live retrieval, delivery and billing tests from the repository root:

```powershell
powershell -NoProfile -ExecutionPolicy Bypass -File .\scripts\test-youtube-live.ps1
```

The script enables live tests only for its run and restores the previous setting.

From `missourai_django`, in PowerShell:

```powershell
$env:RUN_YOUTUBE_LIVE_TESTS="1"
poetry run python manage.py test transcription.tests.test_youtube_live_delivery --verbosity 2
```

Set `YOUTUBE_LIVE_AUDIO_URL=https://www.youtube.com/watch?v=93hq0YU3Gqk`
in the root `.env`. This short animal video was captionless on 2026-12-19.
It verifies retrieval and audio processing with mocked transcription responses;
it is not a suitable manual English-recognition fixture. Real transcription of
this animal clip can fail English-language verification, as observed manually.
Mocked English detection in a passing test does not establish actual spoken
language or transcription quality. A manual audio-path test needs a short clip
with clear English speech and no usable English captions. Recheck caption
availability before using a public URL; do not assume it remains captionless.
`YOUTUBE_LIVE_CAPTION_URL` optionally overrides the default English-caption video.
Public videos may change or become unavailable. The lower-level retrieval suite
is `transcription.tests.test_youtube_live`; it explicitly checks for absent English
caption tracks on the audio fixture.

The delivery suite exercises authenticated HTTP submission, the queued task's
actual arguments, live retrieval, FFmpeg, persistence, billing finalization and
the rendered transcript page. Only broker dispatch and the OpenAI SDK are
replaced. Tasks run synchronously, so broker transport and worker deployment
are outside coverage. No tagging or summary is requested. SDK construction is
mocked and the key is a dummy; positive charges exist only in the test database.
This differs from a manual run with `MODEL_ENV=test` or `prod`, which makes real
model calls and can incur provider costs even if delivery fails and the app
records the attempt as nonbillable. Captions avoid transcription charges, but
requested tagging or summaries can still make paid model calls in those modes.

Four integration cases cover caption delivery without transcription usage,
audio delivery with duration/rate/multiplier billing, provider failure without
delivery or billing, and failed delivery after successful provider work without
billing. Owner access and rejection of another user's access are also checked.
Existing unit tests retain detailed coverage of caption normalization, language
rejection, duplicate jobs, retries and tagging; these tests add live HTTP-to-ledger
integration rather than reproducing that case matrix.

Without `RUN_YOUTUBE_LIVE_TESTS=1`, live tests are skipped by the normal suite.
Remove that variable before running ordinary regression tests:

```powershell
Remove-Item Env:RUN_YOUTUBE_LIVE_TESTS -ErrorAction SilentlyContinue
poetry run python manage.py test transcription
```
