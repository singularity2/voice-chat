"""Groq STT provider — uses Groq's hosted Whisper API."""

import logging
from datetime import datetime, timezone

from groq import AsyncGroq

from app import usage
from app.config import settings

logger = logging.getLogger(__name__)

_client: AsyncGroq | None = None


def _record_request() -> int:
    """Increment and log the running daily Groq STT request count (persisted)."""
    count = usage.record("stt:groq")
    today = datetime.now(timezone.utc).date().isoformat()
    logger.info("Groq STT request %d today (%s)", count, today)
    if count >= settings.groq_stt_daily_limit:
        logger.warning(
            "Groq STT daily request count (%d) has reached the configured "
            "limit of %d for %s",
            count,
            settings.groq_stt_daily_limit,
            today,
        )
    return count


def get_client() -> AsyncGroq:
    global _client
    if _client is None:
        if not settings.groq_api_key:
            raise RuntimeError("GROQ_API_KEY not set")
        _client = AsyncGroq(api_key=settings.groq_api_key)
    return _client


async def transcribe(audio_data: bytes, sample_rate: int = 16000) -> str:
    client = get_client()
    # Groq expects a file-like object; wrap bytes as a WAV buffer
    import io
    import wave

    buf = io.BytesIO()
    with wave.open(buf, "wb") as wf:
        wf.setnchannels(1)
        wf.setsampwidth(2)  # int16
        wf.setframerate(sample_rate)
        wf.writeframes(audio_data)
    buf.seek(0)
    buf.name = "audio.wav"

    _record_request()
    transcription = await client.audio.transcriptions.create(
        file=buf,
        model=settings.groq_stt_model,
        language="en",
    )
    return transcription.text.strip()
