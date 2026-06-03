import logging

import ctranslate2
from faster_whisper import WhisperModel

from app.config import settings

logger = logging.getLogger(__name__)


def create_whisper_model() -> WhisperModel:
    try:
        ctranslate2.get_supported_compute_types("cuda")
        device = "cuda"
        compute_type = "float16"
    except (RuntimeError, ValueError):
        device = "cpu"
        compute_type = "int8"

    logger.info(f"Whisper using device={device}, compute_type={compute_type}")
    return WhisperModel(settings.whisper_model, device=device, compute_type=compute_type)
