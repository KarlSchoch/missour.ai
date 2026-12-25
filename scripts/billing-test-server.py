"""Disposable Playwright fixture. Never import this from the application."""
import os
import sys
import tempfile
import threading
from contextlib import ExitStack
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch
from urllib.parse import parse_qs

root = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(root / "missourai_django"))
docker = os.getenv("BILLING_DOCKER") == "1"
live = os.getenv("BILLING_LIVE") == "1"
if live and not docker:
    raise SystemExit("Use the dedicated billing Compose project for live tests.")
os.environ.update(
    DJANGO_SETTINGS_MODULE="missourai_web_app.settings", DJANGO_VITE_DEV="false",
    DEBUG="False", MODEL_ENV="test", OPENAI_API_KEY="billing-fixture",
    TRANSCRIPTION_MODEL="gpt-transcribe", TRANSCRIPTION_MAX_CONCURRENT_CHUNKS="1",
    CELERY_BROKER_URL="amqp://billing:fixture@broker:5672//" if docker else "memory://",
    DJANGO_ALLOWED_HOSTS="localhost,127.0.0.1,billing-app", DJANGO_LOG_DIR="",
    SECRET_KEY=os.urandom(32).hex(),
)
if not live:
    os.environ.update(SUPADATA_API="fixture", YOUTUBE_DATA_API_KEY="fixture")
elif not os.getenv("SUPADATA_API") or not os.getenv("YOUTUBE_DATA_API_KEY"):
    raise SystemExit("Live billing tests require SUPADATA_API and YOUTUBE_DATA_API_KEY.")

with tempfile.TemporaryDirectory(prefix="billing-e2e-") as directory, ExitStack() as stack:
    import django
    from django.conf import settings

    settings.DATABASES["default"]["NAME"] = str(Path(directory) / "db.sqlite3")
    settings.MEDIA_ROOT = str(Path(directory) / "media")
    settings.SESSION_COOKIE_SECURE = settings.CSRF_COOKIE_SECURE = False
    settings.DJANGO_VITE_MANIFEST_PATH = root / "frontend/dist/manifest.json"
    settings.STORAGES = {"default": {"BACKEND": "django.core.files.storage.FileSystemStorage"},
                         "staticfiles": {"BACKEND": "django.contrib.staticfiles.storage.StaticFilesStorage"}}
    settings.CELERY_TASK_ALWAYS_EAGER = False
    settings.CELERY_TASK_DEFAULT_QUEUE = "billing-e2e"
    settings.PASSWORD_HASHERS = ["django.contrib.auth.hashers.MD5PasswordHasher"]
    django.setup()

    from celery.contrib.testing.worker import start_worker
    from django.contrib.auth import get_user_model
    from django.core.management import call_command
    from django.http import JsonResponse
    from django.urls import path
    from django.views.decorators.http import require_POST
    from missourai_web_app.celery import app
    from missourai_web_app.urls import urlpatterns
    from transcription import tasks
    from transcription.models import TranscriptionBillingAttempt
    from transcription.transcription_utils import supadata
    from transcription.transcription_utils.sources import SourceError
    from transcription.transcription_utils.youtube import RetrievalBlocked, YouTubeSource

    call_command("migrate", verbosity=0, interactive=False)
    call_command("validate_usage_pricing")
    scenarios = ["live"] if live else ["free", "blocked", "generated", "pending", "failed", "rejected", "async", "file", "pricing"]
    for name in scenarios:
        get_user_model().objects.create_user(username=name, password="billing-fixture", is_superuser=name != "free")
    release = threading.Event()

    @require_POST
    def control(request, action):
        # Available only on this throwaway server, never registered in production.
        if not request.user.is_superuser or live:
            return JsonResponse({}, status=403)
        if action == "release" and request.user.username == "pending":
            release.set()
        elif action == "confirm" and request.user.username == "async":
            attempt = TranscriptionBillingAttempt.objects.get(background_job__created_by=request.user)
            call_command("reconcile_transcription_billing", attempt_id=attempt.pk, supadata_credits=6)
        else:
            return JsonResponse({}, status=400)
        return JsonResponse({"ok": True})

    sdk = stack.enter_context(patch("transcription.transcription_utils.transcription_manager.OpenAI"))
    sdk.return_value.audio.transcriptions.create.return_value = SimpleNamespace(
        text="Uploaded file transcript", id="fixture-file")
    real_delivery = tasks.record_transcript_delivery

    if not live:
        urlpatterns.append(path("billing-fixture/<str:action>/", control))

        def retrieve(self, operation, url, *args):
            video = url.split("=")[-1]
            if operation in ("metadata", "youtube_api"):
                if operation == "metadata" and video == "blocked0001":
                    raise RetrievalBlocked("YouTube requires verification from this server.")
                info = dict(id=video, title="Hearing " + video, duration=120, availability="public",
                            live_status="not_live")
                if video.startswith(("free", "generated")):
                    info["subtitles"] = {"en": [{"ext": "json3", "url": "https://www.youtube.com/api/timedtext?v=" + video}]}
                return info
            if operation == "caption":
                if video.startswith("generated"):
                    raise SourceError("Direct captions unavailable.")
                return {"events": [{"tStartMs": 0, "dDurationMs": 1000, "segs": [{"utf8": "Free public captions"}]}]}
            if operation == "supadata":
                return supadata.youtube_transcript(url, 20)
            raise AssertionError("Unexpected provider path " + operation)

        def provider(path, timeout):
            if path == "/async-job":
                return 200, dict(status="completed", lang="en", content=[
                    dict(offset=0, duration=1000, text="Asynchronous hearing")]), 0
            params = parse_qs(path.lstrip("?"))
            assert params["mode"] == ["auto"]
            video = params["url"][0].split("=")[-1]
            if video.startswith("rejected"):
                raise SourceError("Supadata request failed.")
            if video.startswith("async"):
                return 202, {"jobId": "async-job"}, 4
            generated = video.startswith("generated")
            return 200, dict(lang="en", source="generated" if generated else "native", content=[
                dict(offset=0, duration=1000, text="Supadata hearing " + video)]), 4 if generated else 1

        def deliver(attempt_id, *args, **kwargs):
            user = TranscriptionBillingAttempt.objects.get(pk=attempt_id).background_job.created_by.username
            if user == "pending" and not release.wait(60):
                raise TimeoutError("Test did not release delivery")
            if user == "failed":
                raise RuntimeError("Injected failure before transcript save")
            return real_delivery(attempt_id, *args, **kwargs)

        stack.enter_context(patch.object(YouTubeSource, "retrieve", retrieve))
        stack.enter_context(patch.object(supadata, "_transcript_request", provider))
        stack.enter_context(patch.object(tasks, "record_transcript_delivery", deliver))

    stack.enter_context(start_worker(app, pool="solo", concurrency=1, perform_ping_check=False,
                                     loglevel="WARNING", shutdown_timeout=15))
    address = "0.0.0.0" if docker else "127.0.0.1"
    call_command("runserver", address + ":8766", "--insecure", use_reloader=False)
