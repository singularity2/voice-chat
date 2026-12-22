"""Azure AI Speech TTS provider — REST API returning raw 24kHz int16 PCM."""

import logging
from xml.sax.saxutils import escape, quoteattr

import httpx

from app.config import settings

logger = logging.getLogger(__name__)

_client: httpx.AsyncClient | None = None


def _get_client() -> httpx.AsyncClient:
    global _client
    if _client is None:
        _client = httpx.AsyncClient(timeout=httpx.Timeout(30.0))
    return _client


def resolve_voice(voice: str | None) -> str:
    """Use the session voice if it's an Azure voice name (e.g. en-US-AvaNeural), else the default."""
    if voice and voice.count("-") >= 2:
        return voice
    return settings.azure_speech_voice


def build_ssml(text: str, voice: str) -> str:
    lang = "-".join(voice.split("-")[:2])
    return (
        f"<speak version='1.0' xml:lang={quoteattr(lang)}>"
        f"<voice name={quoteattr(voice)}>{escape(text)}</voice></speak>"
    )


async def synthesize(text: str, voice: str | None = None) -> bytes | None:
    if not settings.azure_speech_key:
        logger.error("AZURE_SPEECH_KEY not set")
        return None

    voice = resolve_voice(voice)
    try:
        response = await _get_client().post(
            f"https://{settings.azure_speech_region}.tts.speech.microsoft.com/cognitiveservices/v1",
            headers={
                "Ocp-Apim-Subscription-Key": settings.azure_speech_key,
                "Content-Type": "application/ssml+xml",
                # Matches the 24kHz mono int16 PCM the frontend plays.
                "X-Microsoft-OutputFormat": "raw-24khz-16bit-mono-pcm",
                "User-Agent": "voice-chat",
            },
            content=build_ssml(text, voice).encode("utf-8"),
        )
        response.raise_for_status()
        return response.content
    except Exception as e:
        logger.error(f"Azure TTS error ({voice}): {e}")
        return None
