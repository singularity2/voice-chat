"""WebSocket server — handles audio streaming between client and voice pipeline."""

import asyncio
import json
import logging
import struct

from fastapi import FastAPI, WebSocket, WebSocketDisconnect
from fastapi.middleware.cors import CORSMiddleware

from app.config import settings
from app.mcp.client import MCPManager
from app.pipeline.voice_pipeline import VoicePipeline

logging.basicConfig(level=logging.INFO)
logger = logging.getLogger(__name__)

app = FastAPI(title="Voice Assistant")
app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_methods=["*"],
    allow_headers=["*"],
)

mcp_manager = MCPManager()
pipeline = VoicePipeline(mcp_manager)


kokoro_pipeline = None


@app.on_event("startup")
async def startup():
    global kokoro_pipeline
    await mcp_manager.start()
    await pipeline.start()

    if settings.tts_provider == "kokoro":
        try:
            from kokoro import KPipeline
            kokoro_pipeline = KPipeline(lang_code="a")
            # Warm up with a short phrase to load model weights
            for _, _, _ in kokoro_pipeline("ready", voice=settings.kokoro_voice):
                pass
            logger.info("Kokoro TTS pre-loaded")
        except ImportError:
            logger.warning("Kokoro not installed")

    logger.info(f"Server ready on {settings.host}:{settings.port}")


@app.on_event("shutdown")
async def shutdown():
    await mcp_manager.shutdown()


@app.websocket("/ws")
async def websocket_endpoint(ws: WebSocket):
    await ws.accept()
    logger.info("Client connected")

    try:
        while True:
            message = await ws.receive()

            if "bytes" in message:
                audio_data = message["bytes"]
                text = await asyncio.get_event_loop().run_in_executor(
                    None, pipeline.transcribe, audio_data
                )
                if not text:
                    continue

                await ws.send_json({"type": "transcript", "text": text, "role": "user"})

                response_text = ""
                async for chunk in pipeline.generate_response(text):
                    response_text += chunk
                    await ws.send_json({"type": "response_chunk", "text": chunk})

                await ws.send_json({"type": "response_end", "text": response_text})

                audio_bytes = await synthesize_speech(response_text)
                if audio_bytes:
                    await ws.send_bytes(audio_bytes)

            elif "text" in message:
                data = json.loads(message["text"])
                if data.get("type") == "config":
                    logger.info(f"Client config: {data}")

    except WebSocketDisconnect:
        logger.info("Client disconnected")
    except RuntimeError as e:
        if "disconnect" in str(e).lower():
            logger.info("Client disconnected during processing")
        else:
            logger.error(f"WebSocket error: {e}")
    except Exception as e:
        logger.error(f"WebSocket error: {e}", exc_info=True)
        try:
            await ws.close(code=1011)
        except RuntimeError:
            pass


async def synthesize_speech(text: str) -> bytes | None:
    if settings.tts_provider == "kokoro":
        return await _synthesize_kokoro(text)
    elif settings.tts_provider == "openai":
        return await _synthesize_openai(text)
    return None


async def _synthesize_kokoro(text: str) -> bytes | None:
    global kokoro_pipeline
    if kokoro_pipeline is None:
        logger.warning("Kokoro not loaded")
        return None

    try:
        return await asyncio.get_event_loop().run_in_executor(None, _kokoro_sync, text)
    except Exception as e:
        logger.error(f"Kokoro TTS error: {e}")
        return None


def _kokoro_sync(text: str) -> bytes | None:
    import numpy as np

    audio_segments = []
    for _, _, audio in kokoro_pipeline(text, voice=settings.kokoro_voice):
        if audio is not None:
            audio_segments.append(audio)

    if not audio_segments:
        return None

    combined = np.concatenate(audio_segments)
    return (combined * 32767).astype(np.int16).tobytes()


async def _synthesize_openai(text: str) -> bytes | None:
    try:
        import openai

        client = openai.AsyncOpenAI(api_key=settings.openai_api_key)
        response = await client.audio.speech.create(
            model="tts-1",
            voice="alloy",
            input=text,
            response_format="pcm",
        )
        return response.content
    except Exception as e:
        logger.error(f"OpenAI TTS error: {e}")
        return None


@app.get("/health")
async def health():
    return {"status": "ok", "providers": {
        "stt": settings.stt_provider,
        "llm": settings.llm_provider,
        "tts": settings.tts_provider,
    }}
