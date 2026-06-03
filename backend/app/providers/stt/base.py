from abc import ABC, abstractmethod
from typing import AsyncIterator


class STTProvider(ABC):
    @abstractmethod
    async def transcribe(self, audio_frames: AsyncIterator[bytes]) -> AsyncIterator[str]:
        """Stream audio frames in, yield transcription text out."""
        ...
