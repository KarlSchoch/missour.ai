"""Bounded source retrieval. Pass each provider key only to its own operation."""
import json
import os
from pathlib import Path
import subprocess
import sys
import time

from django.conf import settings

from .sources import SourceError


class RetrievalBlocked(SourceError):
    """Direct extraction failed before the video could be checked."""


class YouTubeSource:
    def retrieve(self, operation, source, directory=None):
        command = [sys.executable, str(Path(__file__).with_name("youtube_worker.py")), operation, source,
                   "--max-duration", str(settings.YOUTUBE_MAX_DURATION_SECONDS),
                   "--socket-timeout", str(settings.YOUTUBE_SOCKET_TIMEOUT_SECONDS),
                   "--max-bytes", str(settings.YOUTUBE_MAX_DOWNLOAD_BYTES)]
        if directory:
            command += ["--directory", str(directory)]
        timeout = (settings.YOUTUBE_DOWNLOAD_TIMEOUT_SECONDS if operation in {"audio", "supadata"}
                   else settings.YOUTUBE_RETRIEVAL_TIMEOUT_SECONDS)
        # No whole-job retry. These attempts happen strictly before STT calls.
        env = os.environ.copy()
        env.pop("SUPADATA_API", None)
        env.pop("YOUTUBE_DATA_API_KEY", None)
        if operation == "supadata":
            env["SUPADATA_API"] = settings.SUPADATA_API
        if operation == "youtube_api":
            env["YOUTUBE_DATA_API_KEY"] = settings.YOUTUBE_DATA_API_KEY
        attempts = 1 if operation in {"supadata", "page", "youtube_api"} else settings.YOUTUBE_RETRIEVAL_ATTEMPTS
        for attempt in range(attempts):
            try:
                result = subprocess.run(command, capture_output=True, text=True, encoding="utf-8", timeout=timeout, env=env)
                if result.returncode == 0:
                    return json.loads(result.stdout)
                detail = result.stderr.lower()
                if operation == "youtube_api":
                    from .youtube_api import ERRORS
                    raise SourceError(ERRORS.get(detail.strip(), "Could not verify video details with the YouTube Data API."))
                if operation == "supadata":
                    from .supadata import ERRORS
                    raise SourceError(ERRORS.get(detail.strip(), "Supadata could not retrieve English captions."))
                if "duration limit" in detail:
                    raise SourceError(f"The video exceeds the {settings.YOUTUBE_MAX_DURATION_SECONDS / 3600:g}-hour duration limit.")
                if "completed videos" in detail:
                    raise SourceError("Active, upcoming, or unavailable livestreams are not supported.")
                # "Unavailable" also covers temporary service errors and missing duration.
                if "private video" in detail or "video is private" in detail:
                    raise SourceError("This video is private. Please use a public video.")
                if "age-restricted" in detail or "confirm your age" in detail:
                    raise SourceError("Age-restricted videos are not supported.")
                if "only publicly accessible videos" in detail:
                    raise SourceError("Only publicly accessible videos are supported.")
                if "not a bot" in detail or "confirm you're human" in detail.replace("\u2019", "'"):
                    raise RetrievalBlocked("YouTube requires verification from this server.")
            except (subprocess.TimeoutExpired, json.JSONDecodeError):
                pass
            if attempt + 1 < attempts:
                time.sleep(min(attempt + 1, 3))
        if operation == "metadata":
            raise RetrievalBlocked("Could not retrieve video details from YouTube. Check the link or try again later.")
        messages = {"page": "Could not verify eligibility on the public YouTube page.",
                    "youtube_api": "The YouTube Data API timed out or returned invalid data.",
                    "supadata": "The Supadata caption request timed out or returned invalid data.",
                    "caption": "English captions could not be retrieved.",
                    "audio": "No usable English captions were retrieved and the audio download failed. Please try again later."}
        raise SourceError(messages[operation])
