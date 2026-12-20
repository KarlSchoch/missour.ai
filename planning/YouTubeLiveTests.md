# Live YouTube integration tests

Run the entire frontend and backend suites, including live YouTube tests, from
the repository root:

```powershell
powershell -NoProfile -ExecutionPolicy Bypass -File .\scripts\test-all.ps1
```

Both suites run even if frontend tests fail; the command exits nonzero if either
suite fails. Dependencies must already be installed. The live fixture variables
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
