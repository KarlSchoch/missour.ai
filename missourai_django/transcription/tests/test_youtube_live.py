"""Opt-in live YouTube retrieval; OpenAI is replaced at the SDK boundary.

Run with RUN_YOUTUBE_LIVE_TESTS=1. Set YOUTUBE_LIVE_AUDIO_URL in the root
.env to https://www.youtube.com/watch?v=93hq0YU3Gqk (verified captionless
2026-12-19). This short animal clip tests media handling, not real speech
recognition: detected English and transcript text come from the SDK mock.
"""
import os
import wave
from types import SimpleNamespace
from unittest import skipUnless
from unittest.mock import Mock, patch

from django.test import SimpleTestCase, override_settings

from transcription.transcription_utils.transcription_manager import TranscriptionManager


@skipUnless(os.getenv("RUN_YOUTUBE_LIVE_TESTS") == "1", "Live YouTube tests are opt-in")
@override_settings(SUPADATA_API="")
class LiveYouTubeTests(SimpleTestCase):
    def setUp(self):
        # Prevent all actual SDK construction, even when real credentials exist.
        self.sdk = self.enterContext(patch(
            "transcription.transcription_utils.transcription_manager.OpenAI",
            autospec=True,
        ))
        self.enterContext(patch.dict(os.environ, {
            "MODEL_ENV": "test", "OPENAI_API_KEY": "live-test-dummy-key",
        }))

    def test_live_english_captions(self):
        url = os.getenv("YOUTUBE_LIVE_CAPTION_URL", "https://www.youtube.com/watch?v=aircAruvnKk")
        manager = TranscriptionManager(youtube_url=url, model_name="whisper-1")
        result = manager.process_source()
        self.assertIn(result.provenance, {"creator_captions", "automatic_captions"})
        self.assertTrue(result.text.strip())
        self.sdk.assert_not_called()
        print(f"Live captions: {result.provenance}, {len(result.text)} characters")

    def test_live_audio_with_mocked_openai(self):
        url = os.getenv("YOUTUBE_LIVE_AUDIO_URL")
        if not url:
            self.skipTest("Set YOUTUBE_LIVE_AUDIO_URL to a video without usable English captions")
        from transcription.transcription_utils.youtube import YouTubeSource
        from transcription.transcription_utils.captions import english_tracks
        info = YouTubeSource().retrieve("metadata", url)
        self.assertEqual(list(english_tracks(info)), [],
                         "Fixture now has English captions; choose another video")
        self._check_audio(url)

    def test_live_audio_with_forced_caption_fallback(self):
        # Only caption selection is controlled; retrieval and media processing are live.
        with patch("transcription.transcription_utils.transcription_manager.english_tracks", return_value=[]):
            self._check_audio("https://www.youtube.com/watch?v=jNQXAC9IVRw")

    def _check_audio(self, url):
        submitted = []

        def transcribe(**kwargs):
            with wave.open(kwargs["file"].name, "rb") as audio:
                self.assertEqual(audio.getnchannels(), 1)
                self.assertEqual(audio.getframerate(), 16000)
                self.assertGreater(audio.getnframes(), 0)
            submitted.append(kwargs["file"].name)
            return SimpleNamespace(text="Mocked English transcription.", language="english", _request_id="mock-live-test")

        client = Mock(spec=["audio"])
        client.audio.transcriptions.create.side_effect = transcribe
        self.sdk.return_value = client
        manager = TranscriptionManager(
            api_key="live-test-dummy-key", youtube_url=url,
            model_name="whisper-1", max_concurrent_chunks=1,
        )
        result = manager.process_source()
        self.assertEqual(result.provenance, "audio_transcription",
                         "Choose a fixture without usable English captions")
        self.assertIn("Mocked English transcription.", result.text)
        self.assertTrue(submitted)
        self.assertTrue(all(not os.path.exists(path) for path in submitted))
        self.assertIsNone(manager.normalized_audio_path)
        print(f"Live audio: {len(submitted)} mocked OpenAI call(s); temporary chunks removed")
