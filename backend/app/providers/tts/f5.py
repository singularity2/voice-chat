"""F5-TTS provider — zero-shot voice cloning from reference audio samples."""

import logging
from pathlib import Path

import numpy as np

from app.config import settings

logger = logging.getLogger(__name__)

_f5tts = None
_current_voice = None
_ref_audio = None
_ref_text = None


SUPPORTED_AUDIO_EXTS = (".wav", ".mp3", ".flac", ".ogg", ".m4a")


def _get_voices_dir() -> Path:
    return Path(settings.f5_voices_dir)


def _find_reference_audio(voice_dir: Path) -> Path | None:
    for ext in SUPPORTED_AUDIO_EXTS:
        ref = voice_dir / f"reference{ext}"
        if ref.exists():
            return ref
    return None


def list_voices() -> list[str]:
    voices_dir = _get_voices_dir()
    if not voices_dir.exists():
        return []
    return [d.name for d in voices_dir.iterdir() if d.is_dir() and _find_reference_audio(d)]


def load_model():
    global _f5tts
    if _f5tts is not None:
        return _f5tts

    from f5_tts.api import F5TTS

    import torch
    if torch.cuda.is_available():
        device = "cuda"
    elif torch.backends.mps.is_available():
        device = "mps"
    else:
        device = "cpu"

    _f5tts = F5TTS(device=device)
    logger.info(f"F5-TTS loaded on {device}")
    return _f5tts


def set_voice(voice_name: str):
    global _current_voice, _ref_audio, _ref_text

    voices_dir = _get_voices_dir()
    voice_dir = voices_dir / voice_name

    ref_file = _find_reference_audio(voice_dir)
    if not ref_file:
        logger.error(f"F5-TTS voice '{voice_name}' missing reference audio at {voice_dir}")
        return

    ref_text_file = voice_dir / "reference.txt"
    if ref_text_file.exists():
        _ref_text = ref_text_file.read_text().strip()
    else:
        _ref_text = ""

    _ref_audio = str(ref_file)
    _current_voice = voice_name
    logger.info(f"F5-TTS voice set to '{voice_name}' (ref: {ref_file.name})")


def synthesize_sync(text: str) -> bytes | None:
    global _f5tts

    if _f5tts is None:
        load_model()

    if _ref_audio is None:
        logger.error("F5-TTS: no voice selected (no reference audio)")
        return None

    try:
        wav, sr, _ = _f5tts.infer(
            ref_file=_ref_audio,
            ref_text=_ref_text,
            gen_text=text,
        )
        return (np.clip(wav, -1.0, 1.0) * 32767).astype(np.int16).tobytes()
    except Exception as e:
        logger.error(f"F5-TTS synthesis error: {e}")
        return None
