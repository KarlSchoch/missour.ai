"""HTTP submission -> real YouTube/media -> worker -> ledger -> transcript page.

Opt-in via RUN_YOUTUBE_LIVE_TESTS=1. Supadata requires separate credit opt-in.
Existing unit tests cover caption parsing, retries, deduplication and tagging;
these tests cover their integration with live retrieval and persisted delivery.
"""
import os
from decimal import Decimal, ROUND_HALF_UP
from types import SimpleNamespace
from unittest import skipUnless
from unittest.mock import Mock, patch

from django.contrib.auth import get_user_model
from django.test import TestCase, override_settings
from django.urls import reverse
from django.utils.html import escape

from transcription.models import BackgroundJob, Transcript, TranscriptionBillingAttempt, UsageEvent
from transcription.tasks import transcribe_youtube
from transcription.tests import test_youtube_live
from transcription.transcription_utils.youtube import RetrievalBlocked, YouTubeSource


@skipUnless(os.getenv("RUN_YOUTUBE_LIVE_TESTS") == "1", "Live YouTube tests are opt-in")
@override_settings(TRANSCRIPTION_MODEL="gpt-transcribe", SUPADATA_API="")
class LiveDeliveryBillingTests(TestCase):
    def setUp(self):
        test_youtube_live.LiveYouTubeTests.setUp(self)
        self.sdk.return_value = Mock(spec=["audio"])
        self.enterContext(patch.dict(os.environ, {"TRANSCRIPTION_MAX_CONCURRENT_CHUNKS": "1"}))
        self.user = get_user_model().objects.create_user(username="live-delivery")
        self.client.force_login(self.user)
        self.sdk.return_value.audio.transcriptions.create.return_value = SimpleNamespace(
            text="Mocked live delivery transcript.", languages=[{"code": "en"}], _request_id="live-delivery-mock")

    def submit_and_process(self, url, expected_error=None):
        # Capture the broker boundary, but execute exactly the task arguments the
        # HTTP endpoint queued, after its on-commit callback has run.
        with patch("transcription.views.transcribe_youtube.apply_async") as enqueue:
            with self.captureOnCommitCallbacks(execute=True):
                response = self.client.post(reverse("transcription:submit_youtube"),
                                            {"youtube_url": url, "authorized": True})
            self.assertEqual(response.status_code, 302)
            enqueue.assert_called_once()
            args = enqueue.call_args.kwargs["args"]
        if expected_error:
            with self.assertRaisesRegex(RuntimeError, expected_error):
                transcribe_youtube.run(*args)
        else:
            transcribe_youtube.run(*args)
        return Transcript.objects.get(), TranscriptionBillingAttempt.objects.get()

    def audio_url(self):
        url = os.getenv("YOUTUBE_LIVE_AUDIO_URL")
        if not url:
            self.skipTest("Set YOUTUBE_LIVE_AUDIO_URL to a captionless video")
        return url

    def assert_delivered(self, transcript):
        self.assertEqual(transcript.source_status, "ready")
        self.assertTrue(transcript.transcript_text)
        self.assertEqual(BackgroundJob.objects.get().processing_stage, "complete")
        response = self.client.get(reverse("transcription:view_transcript", args=[transcript.pk]))
        self.assertContains(response, escape(transcript.transcript_text), html=False)
        self.client.force_login(get_user_model().objects.create_user(username="other-viewer"))
        self.assertEqual(self.client.get(reverse("transcription:view_transcript", args=[transcript.pk])).status_code, 403)

    def test_live_captions_deliver_without_transcription_charge(self):
        transcript, attempt = self.submit_and_process(os.getenv(
            "YOUTUBE_LIVE_CAPTION_URL", "https://www.youtube.com/watch?v=aircAruvnKk"))
        self.assertIn(transcript.provenance, {"creator_captions", "automatic_captions"})
        self.assert_delivered(transcript)
        self.assertTrue(attempt.caption_delivery)
        self.assertEqual(attempt.billing_state, "finalized")
        self.assertFalse(UsageEvent.objects.exists())
        self.sdk.assert_not_called()

    @skipUnless(os.getenv("RUN_SUPADATA_LIVE_TESTS") == "1", "Uses Supadata credits")
    @override_settings(SUPADATA_API=os.getenv("SUPADATA_API", ""))
    def test_live_supadata_delivery_after_block(self):
        original = YouTubeSource.retrieve

        def blocked(source, operation, *args):
            if operation == "metadata":
                raise RetrievalBlocked("YouTube requires verification from this server.")
            self.assertIn(operation, ("page", "youtube_api", "supadata"))
            return original(source, operation, *args)

        with patch.object(YouTubeSource, "retrieve", blocked):
            transcript, attempt = self.submit_and_process(os.getenv(
                "YOUTUBE_LIVE_CAPTION_URL", "https://www.youtube.com/watch?v=R9uABTqAKAE"))
        self.assertEqual(transcript.provenance, "supadata_captions")
        self.assert_delivered(transcript)
        self.assertTrue(attempt.caption_delivery)
        self.assertEqual(attempt.billing_state, "finalized")
        self.assertEqual(UsageEvent.objects.get().credits_used, 1)
        self.sdk.assert_not_called()

    def test_live_audio_delivers_and_finalizes_duration_charges(self):
        transcript, attempt = self.submit_and_process(self.audio_url())
        self.assertEqual(transcript.provenance, "audio_transcription")
        self.assert_delivered(transcript)
        self.assertFalse(attempt.caption_delivery)
        self.assertEqual(attempt.billing_state, "finalized")
        events = list(UsageEvent.objects.filter(transcription_attempt=attempt))
        self.assertTrue(events)
        self.assertEqual(len(events), self.sdk.return_value.audio.transcriptions.create.call_count)
        for event in events:
            self.assertEqual(event.status, "succeeded")
            self.assertGreater(event.audio_duration_seconds, 0)
            self.assertGreater(event.base_cost, 0)
            rate = Decimal(event.calculation_details["pricing"]["rate_per_minute"])
            self.assertEqual(event.base_cost, (event.audio_duration_seconds / Decimal("60") * rate).quantize(
                Decimal("0.0000000001"), rounding=ROUND_HALF_UP))
            self.assertEqual(event.billed_cost, (event.base_cost * event.multiplier).quantize(
                Decimal("0.0000000001"), rounding=ROUND_HALF_UP))
            self.assertGreater(event.billed_cost, 0)

    def test_live_audio_provider_failure_has_no_delivery_or_charge(self):
        self.sdk.return_value.audio.transcriptions.create.side_effect = RuntimeError("Mock provider failure")
        self.assert_failed_without_charge(*self.submit_and_process(self.audio_url(), "Mock provider failure"))

    def test_live_audio_delivery_failure_does_not_charge_completed_provider_work(self):
        with patch("transcription.tasks.record_transcript_delivery", side_effect=RuntimeError("Mock delivery failure")):
            transcript, attempt = self.submit_and_process(self.audio_url(), "Mock delivery failure")
        self.sdk.return_value.audio.transcriptions.create.assert_called()
        self.assert_failed_without_charge(transcript, attempt)

    def assert_failed_without_charge(self, transcript, attempt):
        self.assertEqual(transcript.source_status, "failed")
        self.assertEqual(transcript.transcript_text, "")
        self.assertEqual(attempt.billing_state, "not_billable")
        events = UsageEvent.objects.filter(transcription_attempt=attempt)
        self.assertTrue(events.exists())
        self.assertFalse(events.filter(status="succeeded").exists())
        self.assertFalse(events.exclude(billed_cost=Decimal("0")).exists())
