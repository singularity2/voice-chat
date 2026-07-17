"""WebSocket server — handles audio streaming between client and voice pipeline."""

import asyncio
import base64
import json
import logging
import re
from datetime import datetime, timezone
from logging.handlers import RotatingFileHandler
from pathlib import Path

from fastapi import FastAPI, Request, Response, WebSocket, WebSocketDisconnect
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import HTMLResponse, JSONResponse, RedirectResponse

from app import usage
from app.brightidea_oauth import Tokens, oauth
from app.config import settings
from app.mcp.client import MCPManager
from app.mcp.tool_provider import ToolProvider
from app.pipeline.voice_pipeline import VoicePipeline
from app.user_sessions import UserSession as OAuthUserSession
from app.user_sessions import new_sid, registry


def _configure_logging() -> None:
    """Log to the console and to a rotating file (backend/logs/backend.log)."""
    log_path = Path(settings.log_file)
    log_path.parent.mkdir(parents=True, exist_ok=True)
    fmt = logging.Formatter("%(asctime)s %(levelname)s %(name)s: %(message)s")

    file_handler = RotatingFileHandler(
        log_path, maxBytes=5 * 1024 * 1024, backupCount=5, encoding="utf-8"
    )
    file_handler.setFormatter(fmt)

    console_handler = logging.StreamHandler()
    console_handler.setFormatter(fmt)

    root = logging.getLogger()
    root.setLevel(logging.INFO)
    root.handlers.clear()
    root.addHandler(file_handler)
    root.addHandler(console_handler)


_configure_logging()
logger = logging.getLogger(__name__)
logger.info("Logging to %s", Path(settings.log_file).resolve())

app = FastAPI(title="Voice Assistant")
app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_methods=["*"],
    allow_headers=["*"],
)


@app.middleware("http")
async def ensure_session_cookie(request: Request, call_next):
    """Assign a stable per-browser `sid` cookie so OAuth tokens can be bound to it."""
    sid = request.cookies.get(settings.session_cookie_name)
    new = sid is None
    if new:
        sid = new_sid()
    request.state.sid = sid
    response = await call_next(request)
    if new:
        response.set_cookie(
            settings.session_cookie_name,
            sid,
            httponly=True,
            secure=settings.session_cookie_secure,
            samesite="lax",
            max_age=60 * 60 * 24 * 30,
        )
    return response

mcp_manager = MCPManager()
pipeline = VoicePipeline(mcp_manager)

characters: dict = {}
def _default_voice() -> str:
    if settings.tts_provider == "groq":
        return settings.groq_tts_voice
    if settings.tts_provider == "openai":
        return "alloy"
    return settings.kokoro_voice

# Server-level defaults used to initialize each new connection's session.
# These are read-only after startup — per-connection state lives in Session.
default_voice: str = _default_voice()
default_tts_provider: str = settings.tts_provider
default_character_id: str | None = None


class Session:
    """Per-connection conversation state, isolated between clients."""

    def __init__(self):
        self.history: list[dict] = pipeline.new_history()
        self.voice: str = default_voice
        self.tts_provider: str = default_tts_provider
        # Inline Fish Speech voice-clone reference: {"audio": <base64>, "text": <transcript>} or None.
        self.reference: dict | None = None
        # The per-browser OAuth user session (for BrightIdea), bound at connect time.
        self.user: "OAuthUserSession | None" = None
        if default_character_id:
            _apply_character(default_character_id, self)

    async def build_tool_provider(self) -> ToolProvider:
        """Aggregate shared MCP tools with this user's BrightIdea tools (if logged in)."""
        brightidea = await self.user.get_connection() if self.user else None
        return ToolProvider(mcp_manager, brightidea)



kokoro_pipeline = None
_groq_client = None
# Groq TTS rate-limits to ~1 concurrent request; serialize to avoid 429s.
_groq_tts_sem = asyncio.Semaphore(1)

# Providers with an external daily request limit worth warning about.
_TTS_DAILY_LIMITS = {"groq": lambda: settings.groq_tts_daily_limit}


def _record_tts_request(provider: str) -> int:
    """Increment and log the running daily TTS request count for a provider.

    Counts are persisted (via app.usage) and reset at the UTC date rollover.
    Unlike STT (one request per utterance), TTS fires several requests per
    response — one per clause.
    """
    count = usage.record(f"tts:{provider}")
    today = datetime.now(timezone.utc).date().isoformat()
    logger.info(
        "TTS request %d today for provider '%s' (%s)", count, provider, today
    )
    limit_fn = _TTS_DAILY_LIMITS.get(provider)
    if limit_fn is not None and count >= limit_fn():
        logger.warning(
            "TTS daily request count (%d) for provider '%s' has reached the "
            "configured limit of %d for %s",
            count,
            provider,
            limit_fn(),
            today,
        )
    return count


@app.on_event("startup")
async def startup():
    global kokoro_pipeline, characters, default_character_id
    await mcp_manager.start()
    await pipeline.start()

    chars_path = Path(settings.characters_path)
    if chars_path.exists():
        with open(chars_path) as f:
            characters = json.load(f).get("characters", {})
        logger.info(f"Loaded {len(characters)} characters: {list(characters.keys())}")

    if settings.default_character and settings.default_character in characters:
        default_character_id = settings.default_character
        logger.info(f"Default character: {settings.default_character}")

    needs_f5 = settings.tts_provider == "f5" or any(
        c.get("tts_provider", settings.tts_provider) == "f5" for c in characters.values()
    )
    if needs_f5:
        try:
            from app.providers.tts.f5 import list_voices
            voices = list_voices()
            logger.info(f"F5-TTS voices available: {voices} (model loads on first use)")
        except ImportError:
            logger.warning("f5-tts not installed — run: pip install f5-tts")

    needs_kokoro = settings.tts_provider == "kokoro" or any(
        c.get("tts_provider", settings.tts_provider) == "kokoro" for c in characters.values()
    )
    if needs_kokoro:
        try:
            logger.info("Kokoro: importing torch...")
            import torch
            logger.info("Kokoro: importing KPipeline...")
            from kokoro import KPipeline

            if torch.cuda.is_available():
                device = "cuda"
            elif torch.backends.mps.is_available():
                device = "mps"
            else:
                device = "cpu"

            logger.info(f"Kokoro: creating pipeline on {device}...")
            kokoro_pipeline = KPipeline(lang_code="a", device=device)
            logger.info("Kokoro: running warmup...")
            for _, _, _ in kokoro_pipeline("ready", voice=settings.kokoro_voice):
                pass
            logger.info(f"Kokoro TTS pre-loaded on {device}")
        except ImportError:
            logger.warning("Kokoro not installed")

    needs_fish_speech = settings.tts_provider == "fish_speech" or any(
        c.get("tts_provider", settings.tts_provider) == "fish_speech" for c in characters.values()
    )
    if needs_fish_speech:
        await _check_fish_speech_device()

    logger.info(f"Server ready on {settings.host}:{settings.port}")


@app.on_event("shutdown")
async def shutdown():
    await mcp_manager.shutdown()
    await registry.shutdown()


def _browser_origin(request: Request) -> str:
    """Reconstruct the origin the browser loaded the app from.

    The vite dev proxy forwards the original Host header (no changeOrigin), so the
    Host reflects whatever URL the user is on (localhost, LAN IP, hostname). This lets
    the OAuth redirect_uri match that origin instead of a hardcoded public_base_url.
    """
    host = request.headers.get("host")
    if not host:
        return settings.public_base_url
    proto = request.headers.get("x-forwarded-proto", "https")
    return f"{proto}://{host}"


@app.get("/oauth/brightidea/login")
async def brightidea_login(request: Request):
    """Start the OAuth flow: 302-redirect the popup to BrightIdea's authorize page."""
    sid = request.state.sid
    user = await registry.get_or_create(sid)
    origin = _browser_origin(request)
    try:
        url, state, verifier = await oauth.build_authorization_url(origin)
    except Exception as e:
        logger.error(f"BrightIdea login init failed: {e}")
        return JSONResponse({"error": "oauth_init_failed"}, status_code=502)
    user.pending[state] = (verifier, origin)
    return RedirectResponse(url)


@app.get("/oauth/brightidea/callback")
async def brightidea_callback(request: Request):
    """OAuth redirect target: exchange the code, store tokens, close the popup."""
    sid = request.state.sid
    params = request.query_params
    error = params.get("error")
    code = params.get("code")
    state = params.get("state")
    user = registry.get(sid)

    if error:
        return _popup_result_html(False, f"Authorization denied ({error})")
    if not code or not state or user is None or state not in user.pending:
        return _popup_result_html(False, "Invalid or expired login request")

    verifier, origin = user.pending.pop(state)
    try:
        tokens: Tokens = await oauth.exchange_code(code, verifier, origin)
        await user.set_tokens(tokens, origin)
        # Establish the connection now so tool listing is ready and errors surface early.
        conn = await user.get_connection()
        if conn is None:
            return _popup_result_html(False, "Logged in but could not reach BrightIdea")
    except Exception as e:
        logger.error(f"BrightIdea token exchange failed: {e}")
        return _popup_result_html(False, "Login failed during token exchange")

    logger.info("BrightIdea login succeeded for a session")
    return _popup_result_html(True, "Logged in to BrightIdea")


@app.get("/oauth/brightidea/status")
async def brightidea_status(request: Request):
    user = registry.get(request.state.sid)
    return {"logged_in": bool(user and user.logged_in)}


@app.post("/oauth/brightidea/logout")
async def brightidea_logout(request: Request):
    user = registry.get(request.state.sid)
    if user:
        await user.logout()
    return {"logged_in": False}


def _popup_result_html(success: bool, message: str) -> HTMLResponse:
    """Small page that notifies the opener window and closes the popup."""
    payload = json.dumps({"type": "brightidea-oauth", "success": success, "message": message})
    html = f"""<!doctype html>
<html><head><meta charset="utf-8"><title>BrightIdea Login</title></head>
<body style="font-family: system-ui; background:#0a0a0f; color:#e0e0e0; text-align:center; padding-top:3rem;">
<p>{message}. You can close this window.</p>
<script>
  try {{ if (window.opener) window.opener.postMessage({payload}, "*"); }} catch (e) {{}}
  setTimeout(function () {{ window.close(); }}, 800);
</script>
</body></html>"""
    return HTMLResponse(html)


CLAUSE_BREAK = re.compile(r'(?<=[.!?…;:,\-])\s|(?<=\n)')
MIN_CLAUSE_CHARS = 15


async def stream_response(ws: WebSocket, user_text: str, cancel: asyncio.Event, session: "Session"):
    """Generate LLM response and stream TTS clause-by-clause for low latency."""
    await ws.send_json({"type": "transcript", "text": user_text, "role": "user"})

    response_text = ""
    clause_buffer = ""

    try:
        provider = await session.build_tool_provider()
        async for chunk in pipeline.generate_response(user_text, session.history, provider):
            if cancel.is_set():
                break
            response_text += chunk
            clause_buffer += chunk
            await ws.send_json({"type": "response_chunk", "text": chunk})

            parts = CLAUSE_BREAK.split(clause_buffer)
            if len(parts) > 1:
                pending = ""
                for clause in parts[:-1]:
                    if cancel.is_set():
                        break
                    clause = clause.strip()
                    if not clause:
                        continue
                    pending = (pending + " " + clause).strip() if pending else clause
                    if len(pending) >= MIN_CLAUSE_CHARS:
                        audio_bytes = await synthesize_speech(pending, session)
                        if audio_bytes:
                            await ws.send_bytes(audio_bytes)
                        pending = ""
                clause_buffer = (pending + " " + parts[-1]).strip() if pending else parts[-1]

        if not cancel.is_set() and clause_buffer.strip():
            audio_bytes = await synthesize_speech(clause_buffer.strip(), session)
            if audio_bytes:
                await ws.send_bytes(audio_bytes)
    except (WebSocketDisconnect, RuntimeError):
        raise
    except Exception as e:
        logger.error(f"Response generation failed: {e}", exc_info=True)
        try:
            await ws.send_json({"type": "error", "text": f"Response generation failed: {e}"})
        except (WebSocketDisconnect, RuntimeError):
            pass

    await ws.send_json({"type": "response_end", "text": response_text})


@app.websocket("/ws")
async def websocket_endpoint(ws: WebSocket):
    await ws.accept()
    logger.info("Client connected")

    cancel = asyncio.Event()
    response_task: asyncio.Task | None = None
    audio_chunks: list[bytes] = []
    session = Session()
    sid = ws.cookies.get(settings.session_cookie_name)
    if sid:
        session.user = await registry.get_or_create(sid)

    try:
        while True:
            message = await ws.receive()

            if "bytes" in message:
                audio_chunks.append(message["bytes"])

            elif "text" in message:
                data = json.loads(message["text"])
                if data.get("type") == "audio_commit":
                    if not audio_chunks:
                        continue
                    combined = b"".join(audio_chunks)
                    audio_chunks.clear()

                    text = await pipeline.transcribe(combined)
                    if not text:
                        continue

                    if response_task and not response_task.done():
                        cancel.set()
                        await response_task

                    cancel.clear()
                    response_task = asyncio.create_task(stream_response(ws, text, cancel, session))

                elif data.get("type") == "interrupt":
                    cancel.set()
                    audio_chunks.clear()
                    if response_task and not response_task.done():
                        await response_task
                    response_task = None
                    logger.info("Response interrupted by user")
                elif data.get("type") == "config":
                    logger.info(f"Client config: {data}")
                elif data.get("type") == "text_input":
                    text = data.get("text", "").strip()
                    if text:
                        if response_task and not response_task.done():
                            cancel.set()
                            await response_task

                        cancel.clear()
                        response_task = asyncio.create_task(stream_response(ws, text, cancel, session))
                elif data.get("type") == "set_character":
                    char_id = data.get("character")
                    if char_id in characters:
                        _apply_character(char_id, session)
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
    finally:
        cancel.set()
        if response_task and not response_task.done():
            await response_task


async def synthesize_speech(text: str, session: "Session") -> bytes | None:
    _record_tts_request(session.tts_provider)
    if session.tts_provider == "kokoro":
        return await _synthesize_kokoro(text, session.voice)
    elif session.tts_provider == "openai":
        return await _synthesize_openai(text)
    elif session.tts_provider == "fish_speech":
        return await _synthesize_fish_speech(text, session)
    elif session.tts_provider == "f5":
        return await _synthesize_f5(text)
    elif session.tts_provider == "groq":
        return await _synthesize_groq(text, session.voice)
    return None


async def _synthesize_kokoro(text: str, voice: str) -> bytes | None:
    global kokoro_pipeline
    if kokoro_pipeline is None:
        logger.warning("Kokoro not loaded")
        return None

    try:
        return await asyncio.get_event_loop().run_in_executor(None, _kokoro_sync, text, voice)
    except Exception as e:
        logger.error(f"Kokoro TTS error: {e}")
        return None


def _kokoro_sync(text: str, voice: str) -> bytes | None:
    import numpy as np

    audio_segments = []
    for _, _, audio in kokoro_pipeline(text, voice=voice):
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


def _get_groq_client():
    global _groq_client
    if _groq_client is None:
        from groq import AsyncGroq
        _groq_client = AsyncGroq(api_key=settings.groq_api_key)
    return _groq_client


async def _synthesize_groq(text: str, voice: str) -> bytes | None:
    try:
        async with _groq_tts_sem:
            client = _get_groq_client()
            response = await client.audio.speech.create(
                model=settings.groq_tts_model,
                voice=voice,
                input=text,
                response_format="wav",
            )
            return _wav_to_pcm_int16(await response.read())
    except Exception as e:
        logger.error(f"Groq TTS error: {e}")
        return None


def _wav_to_pcm_int16(wav_bytes: bytes, target_sample_rate: int = 24000) -> bytes:
    """Convert WAV bytes to raw int16 PCM at the sample rate the frontend expects."""
    import io

    import numpy as np
    import soundfile as sf

    audio, sample_rate = sf.read(io.BytesIO(wav_bytes), dtype="float32")
    if audio.ndim > 1:
        audio = audio.mean(axis=1)

    if sample_rate != target_sample_rate:
        duration = len(audio) / sample_rate
        target_length = int(duration * target_sample_rate)
        if target_length > 0:
            indices = np.linspace(0, len(audio) - 1, target_length)
            audio = np.interp(indices, np.arange(len(audio)), audio)

    return (np.clip(audio, -1.0, 1.0) * 32767).astype(np.int16).tobytes()


async def _synthesize_f5(text: str) -> bytes | None:
    from app.providers.tts.f5 import synthesize_sync

    try:
        return await asyncio.get_event_loop().run_in_executor(None, synthesize_sync, text)
    except Exception as e:
        logger.error(f"F5-TTS error: {e}")
        return None


async def _check_fish_speech_device() -> None:
    """Timed warmup synthesis to detect a slow (likely CPU-bound) Fish Speech server.

    Does not fall back to another provider — only logs a prominent warning so the
    provider can be removed if it isn't fast enough.
    """
    import time

    warmup_text = "Warming up the speech engine."
    start = time.perf_counter()
    audio = await _synthesize_fish_speech(warmup_text)
    elapsed = time.perf_counter() - start

    if audio is None:
        logger.warning(
            f"Fish Speech warmup failed — server unreachable at {settings.fish_speech_url}. "
            "Speech will be silent for this provider until it is reachable."
        )
        return

    if elapsed > settings.fish_speech_warmup_max_seconds:
        logger.warning(
            f"Fish Speech warmup took {elapsed:.1f}s for a short phrase "
            f"(threshold {settings.fish_speech_warmup_max_seconds:.1f}s). "
            "This is far too slow for real-time and usually means the Fish Speech "
            "server is running on CPU (check its logs for 'CUDA is not available'). "
            "Fix its torch/CUDA install or remove the fish_speech provider."
        )
    else:
        logger.info(f"Fish Speech warmup OK ({elapsed:.2f}s)")


async def _synthesize_fish_speech(text: str, session: "Session | None" = None) -> bytes | None:
    try:
        import httpx

        voice = session.voice if session else settings.fish_speech_voice
        reference = session.reference if session else None
        payload = {
            "text": text,
            "format": "wav",
            "chunk_length": 200,
            "streaming": False,
        }
        if reference:
            # Inline voice cloning: send the reference audio + transcript directly.
            # use_memory_cache lets the server reuse the encoded reference across clauses.
            payload["references"] = [reference]
            payload["use_memory_cache"] = "on"
        elif voice and voice != "default":
            payload["reference_id"] = voice

        async with httpx.AsyncClient() as client:
            response = await client.post(
                f"{settings.fish_speech_url}/v1/tts",
                json=payload,
                timeout=httpx.Timeout(30.0, read=900.0),
            )
            response.raise_for_status()
            return _wav_to_pcm_int16(response.content)
    except Exception as e:
        logger.error(f"Fish Speech TTS error: {e}")
        return None


def _resolve_reference_path(p: str) -> Path:
    path = Path(p)
    if path.is_absolute() or path.exists():
        return path
    return Path(settings.fish_speech_voices_dir) / p


def _load_fish_reference(char: dict) -> dict | None:
    """Build an inline Fish Speech clone reference from a character's audio sample + transcript.

    Returns {"audio": <base64>, "text": <transcript>} or None to fall back to reference_id/default.
    """
    audio_path = char.get("reference_audio")
    text = char.get("reference_text")
    if not audio_path or not text:
        return None

    path = _resolve_reference_path(audio_path)
    if not path.exists():
        logger.warning(
            f"Fish reference audio not found: {path} — falling back to reference_id/default"
        )
        return None

    try:
        audio_b64 = base64.b64encode(path.read_bytes()).decode("ascii")
    except Exception as e:
        logger.error(f"Failed to read Fish reference audio {path}: {e}")
        return None

    logger.info(f"Loaded Fish voice-clone reference from {path}")
    return {"audio": audio_b64, "text": text}


def _apply_character(char_id: str, session: "Session"):
    char = characters[char_id]
    session.voice = char["voice"]
    session.tts_provider = char.get("tts_provider", settings.tts_provider)
    session.history = [{"role": "system", "content": char["system_prompt"]}]

    session.reference = (
        _load_fish_reference(char) if session.tts_provider == "fish_speech" else None
    )

    if session.tts_provider == "f5":
        from app.providers.tts.f5 import set_voice
        set_voice(session.voice)


@app.get("/characters")
async def get_characters():
    return {
        "characters": {
            k: {"name": v["name"], "voice": v["voice"], "system_prompt": v["system_prompt"]}
            for k, v in characters.items()
        },
        "current": default_character_id,
    }


@app.post("/characters/{char_id}")
async def set_character(char_id: str):
    """Set the default character applied to *new* connections.

    Existing connections keep their own per-session character; this only changes
    the starting persona for clients that connect afterwards.
    """
    global default_character_id
    if char_id not in characters:
        return {"error": f"Unknown character: {char_id}", "available": list(characters.keys())}
    default_character_id = char_id
    logger.info(f"Default character for new sessions set to: {char_id}")
    return {"character": char_id, "name": characters[char_id]["name"]}


@app.get("/voices")
async def get_voices():
    voices = {}

    # Kokoro voices
    try:
        from huggingface_hub import list_repo_tree
        files = list_repo_tree("hexgrad/Kokoro-82M", path_in_repo="voices")
        kokoro_voices = []
        for f in files:
            name = f.rfilename.removeprefix("voices/").removesuffix(".pt")
            kokoro_voices.append(name)
        voices["kokoro"] = kokoro_voices
    except Exception as e:
        logger.error(f"Failed to list Kokoro voices: {e}")

    # F5-TTS voices
    try:
        from app.providers.tts.f5 import list_voices
        f5_voices = list_voices()
        if f5_voices:
            voices["f5"] = f5_voices
    except ImportError:
        pass

    return {"voices": voices}


@app.get("/health")
async def health():
    return {"status": "ok", "providers": {
        "stt": settings.stt_provider,
        "llm": settings.llm_provider,
        "tts": settings.tts_provider,
    }}
