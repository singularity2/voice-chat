"""WebSocket server — handles audio streaming between client and voice pipeline."""

import asyncio
import json
import logging
import struct
from pathlib import Path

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

characters: dict = {}
current_voice: str = settings.kokoro_voice


kokoro_pipeline = None


@app.on_event("startup")
async def startup():
    global kokoro_pipeline, characters
    await mcp_manager.start()
    await pipeline.start()

    chars_path = Path("config/characters.json")
    if chars_path.exists():
        with open(chars_path) as f:
            characters = json.load(f).get("characters", {})
        logger.info(f"Loaded {len(characters)} characters: {list(characters.keys())}")

    if settings.tts_provider == "kokoro":
        try:
            import torch
            from kokoro import KPipeline

            if torch.cuda.is_available():
                device = "cuda"
            elif torch.backends.mps.is_available():
                device = "mps"
            else:
                device = "cpu"

            kokoro_pipeline = KPipeline(lang_code="a", device=device)
            for _, _, _ in kokoro_pipeline("ready", voice=settings.kokoro_voice):
                pass
            logger.info(f"Kokoro TTS pre-loaded on {device}")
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
                elif data.get("type") == "set_character":
                    char_id = data.get("character")
                    if char_id in characters:
                        _apply_character(char_id)
                        await ws.send_json({"type": "character_changed", "character": char_id})
                        logger.info(f"Switched to character: {char_id}")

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
    for _, _, audio in kokoro_pipeline(text, voice=current_voice):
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


def _apply_character(char_id: str):
    global current_voice
    char = characters[char_id]
    current_voice = char["voice"]
    pipeline.conversation_history = [{"role": "system", "content": char["system_prompt"]}]


@app.get("/characters")
async def get_characters():
    return {
        "characters": {
            k: {"name": v["name"], "voice": v["voice"]}
            for k, v in characters.items()
        },
        "current": next(
            (k for k, v in characters.items() if v["voice"] == current_voice),
            None,
        ),
    }


@app.get("/health")
async def health():
    return {"status": "ok", "providers": {
        "stt": settings.stt_provider,
        "llm": settings.llm_provider,
        "tts": settings.tts_provider,
    }}
