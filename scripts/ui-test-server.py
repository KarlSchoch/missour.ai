"""Disposable local UI fixture server. Never uses the application database."""
import os
import sys
import tempfile
from datetime import datetime, timezone
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "missourai_django"))
os.environ.update(DJANGO_SETTINGS_MODULE="missourai_web_app.settings", DEBUG="True",
                  DJANGO_VITE_DEV="false", MODEL_ENV="dev", OPENAI_API_KEY="ui-test-dummy")

with tempfile.TemporaryDirectory(prefix="missour-ui-") as directory:
    from django.conf import settings
    settings.DATABASES["default"]["NAME"] = str(Path(directory) / "db.sqlite3")
    settings.SESSION_COOKIE_SECURE = False
    settings.CSRF_COOKIE_SECURE = False
    settings.DJANGO_VITE_MANIFEST_PATH = settings.BASE_DIR.parent / "frontend" / "dist" / "manifest.json"
    settings.CELERY_BROKER_URL = "memory://"
    settings.CELERY_TASK_ALWAYS_EAGER = False
    settings.STORAGES = {"default": {"BACKEND": "django.core.files.storage.FileSystemStorage"},
                         "staticfiles": {"BACKEND": "django.contrib.staticfiles.storage.StaticFilesStorage"}}
    settings.MEDIA_ROOT = str(Path(directory) / "media")
    import django
    django.setup()
    from django.core.management import call_command
    from django.contrib.auth import get_user_model
    from transcription.models import Topic
    call_command("migrate", verbosity=0)
    user = get_user_model().objects.create_user(username="ui-review", password="ui-review-only")
    Topic.objects.create(created_by=user, topic="Public meetings", description="Stable UI fixture")
    with patch("django.utils.timezone.now", return_value=datetime(2026, 12, 15, 12, tzinfo=timezone.utc)):
        call_command("runserver", "127.0.0.1:8765", use_reloader=False)
