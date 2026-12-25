# src/transcription_manager.py
import json
import logging
import math
import os
import subprocess
import tempfile
import time
import wave
from concurrent.futures import ThreadPoolExecutor, as_completed
from typing import Optional

import openai
from django.conf import settings
from django.db import close_old_connections
from django.utils import timezone
from openai import OpenAI

from transcription.models import (
    TaskPricing,
    TranscriptionChunkMetric,
    TranscriptionJobMetric,
    TranscriptionBillingAttempt,
)
from transcription.services.model_calls import (
    is_simulated_model_environment,
    provider_request_id,
    validate_provider_request_id,
    validate_response_text,
)
from transcription.services.pricing import (
    create_pending_usage_event,
    record_supadata_credits,
    create_simulated_usage_event,
    mark_failed,
    mark_reconciliation_required,
    PricingResolutionError,
    resolve_pricing,
)

from transcription.services.transcription_billing import record_transcription_usage
from .sources import SourceError, SourceResult, validate_english_response, validate_video_metadata, youtube_source
from .captions import english_tracks, normalize_json3
from .youtube import RetrievalBlocked, YouTubeSource

logger = logging.getLogger(__name__)

class TranscriptionMediaError(Exception):
    pass


class TranscriptionManager:
    def __init__(
        self,
        api_key: str | None = None,
        file_path: str | None = None,
        max_file_size: int = 20,
        max_split_depth: int = 3,
        min_chunk_duration_sec: int = 15,
        max_concurrent_chunks: int = 2,
        job_metric: Optional[TranscriptionJobMetric] = None,
        model_name: Optional[str] = None,
        youtube_url: str | None = None,
        progress=None,
        metadata_callback=None,
    ):
        if bool(file_path) == bool(youtube_url):
            raise SourceError("Provide exactly one uploaded file or YouTube URL.")
        self.api_key = api_key
        self.client = None
        self.youtube_url = youtube_source(youtube_url)[1] if youtube_url else None
        self.progress = progress or (lambda stage: None)
        self.metadata_callback = metadata_callback or (lambda info: None)
        self.require_english = bool(youtube_url)
        self.retrieval_errors = []
        self.model_name = model_name or settings.TRANSCRIPTION_MODEL
        self.max_file_size = max_file_size
        self.file_path = file_path
        self.max_split_depth = max_split_depth
        self.min_chunk_duration_sec = min_chunk_duration_sec
        self.max_concurrent_chunks = max(1, max_concurrent_chunks)
        self.job_metric = job_metric
        self.issue_marker_template = (
            "[Transcription warning: audio from {start} to {end} "
            "could not be processed automatically.]"
        )
        self.normalized_audio_path: Optional[str] = None
        self.file_duration: Optional[float] = None

        # Calculate chunk settings
        self.chunk_settings = {
            "channels": 1,
            "sample_rate": 16000,
            "bit_depth": 2,
        }
        self.chunk_length_sec = math.floor(
            (self.max_file_size * 1024 * 1024)
            / (
                self.chunk_settings["sample_rate"]
                * self.chunk_settings["bit_depth"]
                * self.chunk_settings["channels"]
            )
        )

        if file_path:
            self._prepare_audio()

    def _prepare_audio(self):
        if not self.api_key:
            raise SourceError("Audio transcription is not configured. Please contact support.")
        self.client = (OpenAI(api_key=self.api_key, timeout=120, max_retries=0)
                       if self.require_english else OpenAI(api_key=self.api_key))
        raw_probe_data = self._probe_media(
            self.file_path,
            read_error_message="Could not read the uploaded media file.",
            inspect_error_message="Could not inspect the uploaded media file.",
        )
        self._ensure_audio_stream(raw_probe_data)
        raw_file_duration = self._duration_from_probe(raw_probe_data)
        if self.require_english and (raw_file_duration is None or not math.isfinite(raw_file_duration)
                or raw_file_duration <= 0 or raw_file_duration > settings.YOUTUBE_MAX_DURATION_SECONDS):
            raise SourceError("The downloaded audio exceeds the duration limit or has no usable duration.")

        try:
            self._normalize_audio_source()

            normalized_probe_data = self._probe_media(
                self.normalized_audio_path,
                read_error_message="Could not read the normalized audio track.",
                inspect_error_message="Could not inspect the normalized audio track.",
            )

            try:
                self.file_duration = float(normalized_probe_data["format"]["duration"])
            except (KeyError, TypeError, ValueError) as exc:
                raise TranscriptionMediaError("Could not determine media duration.") from exc
            self._update_job_metric(
                audio_duration_sec=raw_file_duration,
                normalized_duration_sec=self.file_duration,
                max_concurrent_chunks=self.max_concurrent_chunks,
                model_name=self.model_name,
            )
        except Exception:
            self._cleanup_normalized_audio()
            raise

    def _run_media(self, command, **kwargs):
        if getattr(self, "require_english", False):
            kwargs["timeout"] = settings.YOUTUBE_MEDIA_TIMEOUT_SECONDS
        try:
            return subprocess.run(command, **kwargs)
        except (subprocess.TimeoutExpired, OSError) as exc:
            # ffprobe has no output file; ffmpeg's final argument is the
            # temporary normalized/chunk WAV owned by this manager.
            if command[0] == "ffmpeg":
                self._cleanup_chunk(command[-1])
            message = ("Audio preparation timed out. Please retry or contact support."
                       if isinstance(exc, subprocess.TimeoutExpired)
                       else "Audio processing tools are unavailable. Please contact support.")
            raise SourceError(message) from exc

    def _probe_media(
        self,
        path: str,
        read_error_message: str,
        inspect_error_message: str,
    ) -> dict:
        probe = self._run_media(
            [
                "ffprobe",
                "-v", "quiet",
                "-print_format", "json",
                "-show_streams",
                "-show_entries", "format=duration",
                path,
            ],
            capture_output=True,
            text=True,
        )
        if probe.returncode != 0:
            raise TranscriptionMediaError(read_error_message)

        try:
            return json.loads(probe.stdout)
        except json.JSONDecodeError as exc:
            raise TranscriptionMediaError(inspect_error_message) from exc

    def _duration_from_probe(self, probe_data: dict) -> Optional[float]:
        try:
            return float(probe_data["format"]["duration"])
        except (KeyError, TypeError, ValueError):
            return None

    def _ensure_audio_stream(self, probe_data: dict):
        audio_streams = [
            stream
            for stream in probe_data.get("streams", [])
            if stream.get("codec_type") == "audio"
        ]
        if not audio_streams:
            raise TranscriptionMediaError(
                "The uploaded file does not contain an audio track."
            )

    def _normalize_audio_source(self):
        with tempfile.NamedTemporaryFile(suffix=".wav", delete=False) as tmp_audio:
            self.normalized_audio_path = tmp_audio.name

        result = self._run_media(
            [
                "ffmpeg",
                "-y",
                "-i", self.file_path,
                "-map", "0:a:0",
                "-vn",
                "-af", "aresample=async=1:first_pts=0",
                "-ac", str(self.chunk_settings["channels"]),
                "-ar", str(self.chunk_settings["sample_rate"]),
                "-c:a", "pcm_s16le",
                "-f", "wav",
                self.normalized_audio_path,
            ],
            capture_output=True,
            text=True,
        )

        if result.returncode != 0:
            self._cleanup_normalized_audio()
            raise TranscriptionMediaError(
                "Could not normalize the uploaded audio track."
            )

    def read_audio_chunk(
        self,
        start_time: float = 0,
        duration: Optional[float] = None,
    ) -> tuple[str, float]:
        duration = duration if duration is not None else self.chunk_length_sec

        with tempfile.NamedTemporaryFile(suffix=".wav", delete=False) as tmp_chunk:
            chunk_path = tmp_chunk.name

        started_at = time.perf_counter()
        result = self._run_media(
            [
                "ffmpeg",
                "-y",
                "-ss", str(start_time),
                "-t", str(duration),
                "-i", self.normalized_audio_path,
                "-ac", str(self.chunk_settings["channels"]),
                "-ar", str(self.chunk_settings["sample_rate"]),
                "-c:a", "pcm_s16le",
                "-f", "wav",
                chunk_path,
            ],
            capture_output=True,
            text=True,
        )
        ffmpeg_duration_sec = time.perf_counter() - started_at

        if result.returncode != 0:
            self._cleanup_chunk(chunk_path)
            raise TranscriptionMediaError("Could not extract audio from the uploaded file.")

        return chunk_path, ffmpeg_duration_sec

    def _transcribe_chunk_file(self, chunk_path: str):
        if is_simulated_model_environment():
            logger.info("MODEL_ENV is DEV.  Bypassing external API calls.")
            return "Short transcript text resembling actual API output."

        options = {}
        if getattr(self, "require_english", False) and self.model_name == "whisper-1":
            options["response_format"] = "verbose_json"
        with open(chunk_path, "rb") as audio_file:
            transcript = self.client.audio.transcriptions.create(
                model=self.model_name,
                file=audio_file,
                **options,
            )

        return transcript

    def _submitted_audio_duration(self, chunk_path: str, fallback: float) -> float:
        try:
            with wave.open(chunk_path, "rb") as audio_file:
                frame_rate = audio_file.getframerate()
                if frame_rate:
                    return audio_file.getnframes() / frame_rate
        except (OSError, EOFError, wave.Error):
            logger.warning(
                "Could not inspect submitted chunk duration path=%s; using %.6fs",
                chunk_path,
                fallback,
            )
        return fallback

    def _transcription_idempotency_key(
        self,
        chunk_index: int,
        start_time: float,
        duration: float,
        split_depth: int,
        attempt_id: Optional[int] = None,
    ) -> str:
        job_identity = (
            self.job_metric.background_job_id if self.job_metric else "untracked"
        )
        return (
            f"transcription:{job_identity}:chunk:{chunk_index}:"
            f"start:{round(start_time * 1_000_000)}:"
            f"duration:{round(duration * 1_000_000)}:"
            f"depth:{split_depth}:attempt:{attempt_id or 1}"
        )

    def _billable_transcription_call(
        self,
        chunk_path: str,
        submitted_duration: float,
        chunk_metric: Optional[TranscriptionChunkMetric],
        chunk_index: int,
        start_time: float,
        split_depth: int,
    ) -> str:
        # Unit-style callers without a persisted job cannot establish ownership.
        if self.job_metric is None:
            response = self._transcribe_chunk_file(chunk_path)
            if getattr(self, "require_english", False) and not is_simulated_model_environment():
                validate_english_response(response)
            return getattr(response, "text", response)

        transcript = self.job_metric.transcript
        attempt = TranscriptionBillingAttempt.objects.get(background_job_id=self.job_metric.background_job_id)
        simulated = is_simulated_model_environment()
        idempotency_key = self._transcription_idempotency_key(
            chunk_index,
            start_time,
            submitted_duration,
            split_depth,
            attempt_id=attempt.pk,
        )
        usage_event = None
        inject_failure = (
            settings.DEBUG
            and settings.TRANSCRIPTION_TEST_FAIL_CHUNK > 0
            and chunk_index == settings.TRANSCRIPTION_TEST_FAIL_CHUNK
        )
        try:
            if simulated and not inject_failure:
                resolve_pricing(
                    TaskPricing.TaskType.TRANSCRIPTION,
                    "openai",
                    self.model_name,
                )
            else:
                usage_event = create_pending_usage_event(
                    user=transcript.created_by,
                    task_type=TaskPricing.TaskType.TRANSCRIPTION,
                    provider="openai",
                    model_name=self.model_name,
                    idempotency_key=idempotency_key,
                    transcript=transcript,
                    transcription_chunk=chunk_metric,
                    transcription_attempt=attempt,
                    calculation_details={
                        "submitted_audio_duration_seconds": str(submitted_duration),
                        "split_depth": split_depth,
                    },
                )
        except PricingResolutionError:
            logger.exception(
                "pricing_resolution_failed user_id=%s task=transcription model=%s "
                "background_job_id=%s",
                transcript.created_by_id,
                self.model_name,
                self.job_metric.background_job_id,
            )
            raise
        if usage_event is not None:
            logger.info(
                "usage_event_created usage_event_id=%s user_id=%s "
                "task=transcription model=%s background_job_id=%s status=pending",
                usage_event.pk,
                transcript.created_by_id,
                self.model_name,
                self.job_metric.background_job_id,
            )

        try:
            if inject_failure:
                raise RuntimeError(f"Manual test: forced failure for transcription chunk {chunk_index}.")
            response = self._transcribe_chunk_file(chunk_path)
        except Exception as exc:
            if usage_event is not None:
                mark_failed(usage_event, reason=exc)
            logger.exception(
                "transcription_call_failed usage_event_id=%s background_job_id=%s",
                usage_event.pk if usage_event else None,
                self.job_metric.background_job_id,
            )
            raise

        try:
            transcript_text = validate_response_text(
                getattr(response, "text", response),
                allow_empty=True,
            )
        except Exception as exc:
            if usage_event is not None and not simulated:
                mark_reconciliation_required(
                    usage_event,
                    reason=exc,
                    calculation_details={"provider_response_received": True},
                )
            raise

        request_id = ""
        try:
            request_id = validate_provider_request_id(
                provider_request_id(response)
            )
            if simulated:
                usage_event = create_simulated_usage_event(
                    transcription_attempt=attempt,
                    user=transcript.created_by,
                    task_type=TaskPricing.TaskType.TRANSCRIPTION,
                    provider="openai",
                    model_name=self.model_name,
                    idempotency_key=idempotency_key,
                    provider_request_id=request_id,
                    transcript=transcript,
                    transcription_chunk=chunk_metric,
                    calculation_details={
                        "submitted_audio_duration_seconds": str(submitted_duration),
                        "split_depth": split_depth,
                        "provider_request_id_present": bool(request_id),
                    },
                )
            else:
                usage_event = record_transcription_usage(
                    usage_event,
                    audio_duration_seconds=submitted_duration,
                    provider_request_id=request_id,
                    transcript=transcript,
                    transcription_chunk=chunk_metric,
                    calculation_details={
                        "split_depth": split_depth,
                        "provider_request_id_present": bool(request_id),
                    },
                )
        except Exception as exc:
            if usage_event is not None and not simulated:
                try:
                    usage_event = mark_reconciliation_required(
                        usage_event,
                        reason=exc,
                        provider_request_id=request_id,
                        calculation_details={
                            "provider_response_received": True,
                            "provider_request_id_present": bool(request_id),
                            "split_depth": split_depth,
                        },
                    )
                except Exception:
                    logger.exception(
                        "usage_reconciliation_marking_failed usage_event_id=%s",
                        usage_event.pk,
                    )
            logger.exception(
                "usage_reconciliation_required usage_event_id=%s "
                "provider_request_id=%s background_job_id=%s",
                usage_event.pk if usage_event else None,
                request_id,
                self.job_metric.background_job_id,
            )

        logger.info(
            "usage_event_transition usage_event_id=%s user_id=%s "
            "task=transcription model=%s background_job_id=%s "
            "provider_request_id=%s artifact_id=%s status=%s",
            usage_event.pk if usage_event else None,
            transcript.created_by_id,
            self.model_name,
            self.job_metric.background_job_id,
            request_id,
            chunk_metric.pk if chunk_metric else None,
            usage_event.status if usage_event else "reconciliation_required",
        )
        if getattr(self, "require_english", False) and not simulated:
            validate_english_response(response)
        return transcript_text

    def _should_split_on_error(self, exc: Exception) -> bool:
        if isinstance(exc, TranscriptionMediaError):
            return True

        if isinstance(exc, openai.BadRequestError):
            if exc.code in {"invalid_value", "audio_too_short"}:
                return True

            message = str(exc).lower()
            return "corrupted or unsupported" in message

        return False

    def _format_seconds(self, seconds: float) -> str:
        total = max(0, int(seconds))
        hours, remainder = divmod(total, 3600)
        minutes, secs = divmod(remainder, 60)
        return f"{hours:02d}:{minutes:02d}:{secs:02d}"

    def _issue_marker(self, start_time: float, duration: float) -> str:
        return self.issue_marker_template.format(
            start=self._format_seconds(start_time),
            end=self._format_seconds(start_time + duration),
        )

    def _join_transcript_parts(self, parts: list[str]) -> str:
        return "\n".join(part for part in parts if part).strip()

    def _split_or_mark(
        self,
        start_time: float,
        duration: float,
        split_depth: int,
        chunk_index: int,
        reason: Exception,
    ) -> str:
        if split_depth >= self.max_split_depth or duration <= self.min_chunk_duration_sec:
            logger.warning(
                "Reached transcription fallback limit at %.2fs for %.2fs: %s",
                start_time,
                duration,
                reason,
            )
            raise TranscriptionMediaError(
                f"Could not transcribe the complete audio range at {start_time:.2f}s for {duration:.2f}s."
            ) from reason

        half = duration / 2
        logger.warning(
            "Splitting failed transcription segment at %.2fs for %.2fs (depth %s/%s)",
            start_time,
            duration,
            split_depth + 1,
            self.max_split_depth,
        )

        left = self._transcribe_range_with_fallback(
            start_time=start_time,
            duration=half,
            chunk_index=chunk_index,
            split_depth=split_depth + 1,
        )
        right = self._transcribe_range_with_fallback(
            start_time=start_time + half,
            duration=duration - half,
            chunk_index=chunk_index,
            split_depth=split_depth + 1,
        )
        return self._join_transcript_parts([left, right])

    def _transcribe_range_with_fallback(
        self,
        start_time: float,
        duration: float,
        chunk_index: int,
        split_depth: int = 0,
    ) -> str:
        chunk_path = None
        chunk_metric = self._create_chunk_metric(
            chunk_index=chunk_index,
            start_time=start_time,
            duration=duration,
            split_depth=split_depth,
        )
        total_started_at = time.perf_counter()
        ffmpeg_duration_sec = None
        openai_duration_sec = None
        chunk_file_size_bytes = None
        try:
            try:
                chunk_path, ffmpeg_duration_sec = self.read_audio_chunk(
                    start_time=start_time,
                    duration=duration,
                )
                chunk_file_size_bytes = self._file_size(chunk_path)
                openai_started_at = time.perf_counter()
                submitted_duration = self._submitted_audio_duration(
                    chunk_path,
                    duration,
                )
                transcript = self._billable_transcription_call(
                    chunk_path=chunk_path,
                    submitted_duration=submitted_duration,
                    chunk_metric=chunk_metric,
                    chunk_index=chunk_index,
                    start_time=start_time,
                    split_depth=split_depth,
                )
                openai_duration_sec = time.perf_counter() - openai_started_at
                self._finish_chunk_metric(
                    chunk_metric,
                    status=TranscriptionChunkMetric.Status.SUCCESS,
                    total_duration_sec=time.perf_counter() - total_started_at,
                    chunk_file_size_bytes=chunk_file_size_bytes,
                    ffmpeg_duration_sec=ffmpeg_duration_sec,
                    openai_duration_sec=openai_duration_sec,
                )
                return transcript
            finally:
                self._cleanup_chunk(chunk_path)

        except openai.BadRequestError as exc:
            if exc.code == "audio_too_short":
                logger.info(
                    f"Rejecting incomplete short audio segment at {start_time:.2f}s for {duration:.2f}s"
                )
                self._finish_chunk_metric(
                    chunk_metric,
                    status=TranscriptionChunkMetric.Status.FAILED,
                    total_duration_sec=time.perf_counter() - total_started_at,
                    chunk_file_size_bytes=chunk_file_size_bytes,
                    ffmpeg_duration_sec=ffmpeg_duration_sec,
                    openai_duration_sec=openai_duration_sec,
                    error=exc,
                )
                raise

            if not self._should_split_on_error(exc):
                self._finish_chunk_metric(
                    chunk_metric,
                    status=TranscriptionChunkMetric.Status.FAILED,
                    total_duration_sec=time.perf_counter() - total_started_at,
                    chunk_file_size_bytes=chunk_file_size_bytes,
                    ffmpeg_duration_sec=ffmpeg_duration_sec,
                    openai_duration_sec=openai_duration_sec,
                    error=exc,
                )
                raise

            self._finish_chunk_metric(
                chunk_metric,
                status=TranscriptionChunkMetric.Status.FAILED,
                total_duration_sec=time.perf_counter() - total_started_at,
                chunk_file_size_bytes=chunk_file_size_bytes,
                ffmpeg_duration_sec=ffmpeg_duration_sec,
                openai_duration_sec=openai_duration_sec,
                error=exc,
            )
            return self._split_or_mark(
                start_time=start_time,
                duration=duration,
                split_depth=split_depth,
                chunk_index=chunk_index,
                reason=exc,
            )

        except TranscriptionMediaError as exc:
            self._finish_chunk_metric(
                chunk_metric,
                status=TranscriptionChunkMetric.Status.FAILED,
                total_duration_sec=time.perf_counter() - total_started_at,
                chunk_file_size_bytes=chunk_file_size_bytes,
                ffmpeg_duration_sec=ffmpeg_duration_sec,
                openai_duration_sec=openai_duration_sec,
                error=exc,
            )
            return self._split_or_mark(
                start_time=start_time,
                duration=duration,
                split_depth=split_depth,
                chunk_index=chunk_index,
                reason=exc,
            )
        except Exception as exc:
            self._finish_chunk_metric(
                chunk_metric,
                status=TranscriptionChunkMetric.Status.FAILED,
                total_duration_sec=time.perf_counter() - total_started_at,
                chunk_file_size_bytes=chunk_file_size_bytes,
                ffmpeg_duration_sec=ffmpeg_duration_sec,
                openai_duration_sec=openai_duration_sec,
                error=exc,
            )
            raise

    def _cleanup_chunk(self, chunk_path: Optional[str]):
        if not chunk_path:
            return

        try:
            os.remove(chunk_path)
        except FileNotFoundError:
            pass

    def _file_size(self, path: Optional[str]) -> Optional[int]:
        if not path:
            return None

        try:
            return os.path.getsize(path)
        except OSError:
            return None

    def _update_job_metric(self, **fields):
        if not self.job_metric:
            return

        for field, value in fields.items():
            setattr(self.job_metric, field, value)
        self.job_metric.save(update_fields=list(fields))

    def _create_chunk_metric(
        self,
        chunk_index: int,
        start_time: float,
        duration: float,
        split_depth: int,
    ) -> Optional[TranscriptionChunkMetric]:
        if not self.job_metric:
            return None

        return TranscriptionChunkMetric.objects.create(
            job_metric=self.job_metric,
            chunk_index=chunk_index,
            start_time_sec=start_time,
            duration_sec=duration,
            split_depth=split_depth,
        )

    def _finish_chunk_metric(
        self,
        chunk_metric: Optional[TranscriptionChunkMetric],
        status: str,
        total_duration_sec: float,
        chunk_file_size_bytes: Optional[int] = None,
        ffmpeg_duration_sec: Optional[float] = None,
        openai_duration_sec: Optional[float] = None,
        error: Optional[Exception] = None,
    ):
        if not chunk_metric:
            return

        chunk_metric.status = status
        chunk_metric.finished_at = timezone.now()
        chunk_metric.total_duration_sec = total_duration_sec
        chunk_metric.chunk_file_size_bytes = chunk_file_size_bytes
        chunk_metric.ffmpeg_duration_sec = ffmpeg_duration_sec
        chunk_metric.openai_duration_sec = openai_duration_sec
        if error:
            chunk_metric.error_type = error.__class__.__name__
            chunk_metric.error_message = str(error)
        chunk_metric.save(
            update_fields=[
                "status",
                "finished_at",
                "total_duration_sec",
                "chunk_file_size_bytes",
                "ffmpeg_duration_sec",
                "openai_duration_sec",
                "error_type",
                "error_message",
            ]
        )

    def _cleanup_normalized_audio(self):
        if not self.normalized_audio_path:
            return

        try:
            os.remove(self.normalized_audio_path)
        except FileNotFoundError:
            pass
        finally:
            self.normalized_audio_path = None

    def _build_chunk_ranges(self) -> list[tuple[int, float, float]]:
        chunks = []
        start_time = 0.0
        chunk_index = 1

        while start_time < self.file_duration:
            duration = min(self.chunk_length_sec, self.file_duration - start_time)
            chunks.append((chunk_index, start_time, duration))
            start_time += duration
            chunk_index += 1

        return chunks

    def _transcribe_chunk_range(
        self,
        chunk_index: int,
        target_chunks: int,
        start_time: float,
        duration: float,
    ) -> str:
        close_old_connections()
        try:
            print(f"Processing chunk {chunk_index} of {target_chunks}")
            return self._transcribe_range_with_fallback(
                start_time=start_time,
                duration=duration,
                chunk_index=chunk_index,
                split_depth=0,
            )
        finally:
            close_old_connections()

    def create_transcript(self) -> str:
        if getattr(self, "youtube_url", None):
            return self.process_source().text
        return self._create_audio_transcript()

    def process_source(self) -> SourceResult:
        if not self.youtube_url:
            return SourceResult(self._create_audio_transcript(), "uploaded_audio")
        source = YouTubeSource()
        self.progress("checking_captions")
        video_id, canonical = youtube_source(self.youtube_url)
        errors = []
        try:
            info = source.retrieve("metadata", canonical)
        except RetrievalBlocked as exc:
            if not settings.SUPADATA_API:
                raise
            errors.append(str(exc))
            self.retrieval_errors = errors
            operation = "youtube_api" if settings.YOUTUBE_DATA_API_KEY else "page"
            info = source.retrieve(operation, canonical)
        if info.get("id") != video_id:
            raise SourceError("The retrieved video does not match the submitted URL.")
        validate_video_metadata(info, settings.YOUTUBE_MAX_DURATION_SECONDS)
        self.metadata_callback(info)
        for provenance, language, url in english_tracks(info):
            try:
                data = source.retrieve("caption", url)
                text, warnings = normalize_json3(data, info["duration"], settings.YOUTUBE_CAPTION_GAP_SECONDS)
                return SourceResult(text, provenance, info.get("title") or "", info["duration"], language, warnings, errors)
            except (SourceError, TypeError, ValueError, AttributeError) as exc:
                errors.append(str(exc) if isinstance(exc, SourceError) else "English captions were malformed.")
        if settings.SUPADATA_API:
            self.retrieval_errors = errors
            return self._supadata_transcript(source, canonical, info, errors)
        errors = list(dict.fromkeys(errors)) or ["No usable original English caption track was available."]
        self.retrieval_errors = errors
        if self.model_name not in {"gpt-transcribe", "whisper-1"}:
            raise SourceError("YouTube audio requires a transcription model that reports detected languages (gpt-transcribe or whisper-1).")
        self.progress("downloading_audio")
        try:
            with tempfile.TemporaryDirectory(prefix="missour-youtube-") as directory:
                self.file_path = source.retrieve("audio", self.youtube_url, directory)["path"]
                resolved = os.path.realpath(self.file_path)
                if os.path.commonpath([resolved, os.path.realpath(directory)]) != os.path.realpath(directory):
                    raise SourceError("The audio download returned an invalid file.")
                self.progress("normalizing_audio")
                self._prepare_audio()
                self.progress("transcribing_audio")
                text = self._create_audio_transcript()
                return SourceResult(text, "audio_transcription", info.get("title") or "", info["duration"], retrieval_errors=errors)
        finally:
            self._cleanup_normalized_audio()

    def _supadata_transcript(self, source, canonical, info, errors):
        event = None
        if self.job_metric is not None:
            attempt = TranscriptionBillingAttempt.objects.get(background_job_id=self.job_metric.background_job_id)
            transcript = self.job_metric.transcript
            try:
                event = create_pending_usage_event(
                    user=transcript.created_by, task_type="transcription", provider="supadata",
                    model_name="supadata-youtube", transcript=transcript, transcription_attempt=attempt,
                    idempotency_key=f"supadata:transcription:{attempt.pk}",
                )
            except PricingResolutionError as exc:
                raise SourceError("Supadata transcription pricing is unavailable.") from exc
        try:
            data = source.retrieve("supadata", canonical)
        except SourceError as exc:
            if event is not None:
                mark_failed(event, reason=str(exc))
            raise
        if event is not None:
            record_supadata_credits(event, data)
        if data.get("unusable"):
            raise SourceError("Supadata returned no usable English transcript.")
        text, warnings = normalize_json3(data, info["duration"], settings.YOUTUBE_CAPTION_GAP_SECONDS)
        provenance = "supadata_generated" if data.get("source") == "generated" else "supadata_captions"
        return SourceResult(text, provenance, info.get("title") or "", info["duration"], data["language"], warnings, errors)

    def _create_audio_transcript(self) -> str:
        chunks = self._build_chunk_ranges()
        target_chunks = len(chunks)
        self._update_job_metric(chunk_count=target_chunks)

        try:
            if self.max_concurrent_chunks == 1 or target_chunks <= 1:
                pieces = []
                for chunk_index, start_time, duration in chunks:
                    print(f"Processing chunk {chunk_index} of {target_chunks}")
                    pieces.append(
                        self._transcribe_range_with_fallback(
                            start_time=start_time,
                            duration=duration,
                            chunk_index=chunk_index,
                            split_depth=0,
                        )
                    )
                return self._join_transcript_parts(pieces)

            pieces_by_index = {}
            max_workers = min(self.max_concurrent_chunks, target_chunks)
            with ThreadPoolExecutor(max_workers=max_workers) as executor:
                futures = {
                    executor.submit(
                        self._transcribe_chunk_range,
                        chunk_index,
                        target_chunks,
                        start_time,
                        duration,
                    ): chunk_index
                    for chunk_index, start_time, duration in chunks
                }

                try:
                    for future in as_completed(futures):
                        chunk_index = futures[future]
                        pieces_by_index[chunk_index] = future.result()
                except Exception:
                    for future in futures:
                        future.cancel()
                    raise

            return self._join_transcript_parts([
                pieces_by_index[index]
                for index in sorted(pieces_by_index)
            ])
        finally:
            self._cleanup_normalized_audio()
