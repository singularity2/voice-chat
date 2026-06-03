from faster_whisper import WhisperModel

from app.config import settings


def create_whisper_model() -> WhisperModel:
    return WhisperModel(settings.whisper_model, device="auto", compute_type="auto")
