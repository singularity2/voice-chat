"""Azure AI Speech STT provider — uses the short-audio REST API (utterances up to 60s)."""

import io
import logging
import wave

import httpx

from app import usage
from app.config import settings

logger = logging.getLogger(__name__)

_client: httpx.AsyncClient | None = None


def _get_client() -> httpx.AsyncClient:
    global _client
    if _client is None:
        _client = httpx.AsyncClient(timeout=httpx.Timeout(30.0))
    return _client


def _to_wav(audio_data: bytes, sample_rate: int) -> bytes:
    buf = io.BytesIO()
    with wave.open(buf, "wb") as wf:
        wf.setnchannels(1)
        wf.setsampwidth(2)  # int16
        wf.setframerate(sample_rate)
        wf.writeframes(audio_data)
    return buf.getvalue()


async def transcribe(audio_data: bytes, sample_rate: int = 16000) -> str:
    if not settings.azure_speech_key:
        raise RuntimeError("AZURE_SPEECH_KEY not set")

    url = (
        f"https://{settings.azure_speech_region}.stt.speech.microsoft.com"
        "/speech/recognition/conversation/cognitiveservices/v1"
    )
    usage.record("stt:azure")
    response = await _get_client().post(
        url,
        params={"language": settings.azure_speech_language, "format": "simple"},
        headers={
            "Ocp-Apim-Subscription-Key": settings.azure_speech_key,
            "Content-Type": f"audio/wav; codecs=audio/pcm; samplerate={sample_rate}",
            "Accept": "application/json",
        },
        content=_to_wav(audio_data, sample_rate),
    )
    response.raise_for_status()
    result = response.json()

    status = result.get("RecognitionStatus")
    if status == "Success":
        return result.get("DisplayText", "").strip()
    if status not in ("NoMatch", "InitialSilenceTimeout", "BabbleTimeout"):
        logger.warning(f"Azure STT returned status {status}")
    return ""
