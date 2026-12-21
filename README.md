# Voice Chat

Open-source voice chatbot with swappable STT, LLM, and TTS providers. Always-listening with VAD — no push-to-talk.

## Stack

| Layer | Default | Alternatives |
|-------|---------|--------------|
| STT | Whisper (faster-whisper) | Parakeet, Groq |
| LLM | Deepseek / Qwen | Groq, Claude (Anthropic or Amazon Bedrock), OpenAI, any OpenAI-compatible (Ollama, LM Studio) |
| TTS | Kokoro | Fish Speech, OpenAI TTS, Groq |
| Tools | MCP | Any MCP-compatible server |

## Quick Start

### Prerequisites

- Python 3.12 (`brew install python@3.12`)
- Node.js 20+
- An LLM API key, AWS credentials for Bedrock, or a local LLM via Ollama/LM Studio

### 1. Backend

#### One-time setup

```bash
cd backend
```

Create a virtual environment.

macOS (Homebrew Python 3.12):

```bash
/opt/homebrew/opt/python@3.12/bin/python3.12 -m venv .venv
```

Windows PowerShell:

```powershell
py -3.12 -m venv .venv
```

If that does not work, try:

```powershell
py -3 -m venv .venv
```

or:

```powershell
python -m venv .venv
```

Activate the virtual environment.

macOS/Linux:

```bash
source .venv/bin/activate
```

Windows PowerShell:

```powershell
.venv\Scripts\Activate.ps1
```

If PowerShell blocks activation, run:

```powershell
Set-ExecutionPolicy -Scope Process -ExecutionPolicy Bypass
.venv\Scripts\Activate.ps1
```

Install dependencies and create your environment file:

```bash
pip install -e ".[kokoro,dev]"
cp .env.example .env
```

Edit `.env` and configure your LLM provider.

#### Claude via Amazon Bedrock (optional)

Run `pip install -e ".[bedrock]"` in the activated backend environment. Set
these values in `backend/.env` and restart the backend:

```dotenv
LLM_PROVIDER=bedrock
AWS_REGION=us-east-1
BEDROCK_MODEL=us.anthropic.claude-sonnet-4-6
```

The SDK uses your AWS credentials. Set `AWS_PROFILE` for a named profile.
No Anthropic API key is needed. Choose a Bedrock model or inference profile
available in your region and allow `bedrock:InvokeModelWithResponseStream`.

#### Groq (optional)

For Groq chat with local Whisper and Kokoro, set these in `backend/.env` and restart
the backend. Use a [Groq API key](https://console.groq.com/keys). No extra install
or changes to `OPENAI_*` are needed.

```dotenv
LLM_PROVIDER=groq
GROQ_API_KEY=your-groq-key
GROQ_MODEL=llama-3.3-70b-versatile
GROQ_MAX_COMPLETION_TOKENS=256
```

To use Groq for speech too, run `pip install -e ".[groq]"` in the activated
backend environment. Set `STT_PROVIDER=groq` for transcription or `TTS_PROVIDER=groq`
for spoken replies, or both. Characters can override the TTS provider and voice.

#### Run the backend

With the virtual environment activated:

```bash
python main.py
```

This starts the WebSocket server and loads Kokoro TTS + Whisper STT in-process.

### 2. Frontend

```bash
cd frontend
npm install
npm run dev
```

### 3. Fish Speech (optional)

Only needed if you want to use characters configured with `"tts_provider": "fish_speech"`. Kokoro characters work without this.

**Requirements:**
- NVIDIA GPU with 24GB+ VRAM
- Linux or WSL (no native macOS support)
- System packages: `apt install portaudio19-dev libsox-dev ffmpeg`

**Install:**

```bash
git clone https://github.com/fishaudio/fish-speech.git
cd fish-speech
pip install -e ".[cu129]"  # match your CUDA version: cu126, cu128, cu129
```

**Download the model:**

```bash
# Requires: pip install huggingface_hub[cli]
huggingface-cli download fishaudio/s2-pro --local-dir checkpoints/s2-pro
```

This downloads the S2-Pro model (~4B params, 80+ languages, voice cloning).

**Start the server:**

### Linux/macOS
```bash
python tools/api_server.py \
 --llama-checkpoint-path checkpoints/s2-pro \
 --decoder-checkpoint-path checkpoints/s2-pro/codec.pth \
 --listen 0.0.0.0:8080 \
 --compile
```

### Windows (PowerShell)
```powershell
python tools/api_server.py `
 --llama-checkpoint-path checkpoints/s2-pro `
 --decoder-checkpoint-path checkpoints/s2-pro/codec.pth `
 --listen 0.0.0.0:8080 `
 --compile
```

The `--compile` flag enables kernel fusion for ~10x speedup (first request will be slow while it compiles). The server provides a web UI at `http://localhost:8080/ui` for testing.

**Voice cloning:** Upload reference audio via the web UI or API (`POST /v1/references/add`) to create custom voice IDs. Use that ID as the `"voice"` field in your character config.

Set `FISH_SPEECH_URL=http://localhost:8080` in your `.env`.

### Access

- **Same machine:** https://localhost:3000
- **Other devices on network:** https://\<your-ip\>:3000 (accept the self-signed cert warning)

Voice mode ignores microphone input during playback and briefly afterward to prevent
speaker feedback. With headphones, use `https://localhost:3000/?bargeIn` to interrupt
spoken replies by talking.

`scripts/dev.sh` auto-detects your local IP and regenerates the SSL cert as needed. If you start the frontend manually (`npm run dev`), generate the cert first:

```bash
cd frontend
mkdir -p certs
LOCAL_IP=$(ip route get 1.0.0.0 | awk '/src/{print $NF; exit}')   # Linux
# LOCAL_IP=$(ipconfig getifaddr en0)                               # macOS
openssl req -x509 -newkey rsa:2048 \
  -keyout certs/key.pem -out certs/cert.pem \
  -days 365 -nodes -subj "/CN=voice-assistant" \
  -addext "subjectAltName=IP:${LOCAL_IP},DNS:localhost"
```

## Configuration

All config is via environment variables in `backend/.env`:

```bash
# Pick your LLM provider: deepseek | qwen | openai | anthropic | bedrock | groq
LLM_PROVIDER=deepseek
DEEPSEEK_API_KEY=sk-...

# For local LLMs (Ollama, LM Studio), use the openai provider with a custom base URL:
# LLM_PROVIDER=openai
# OPENAI_BASE_URL=http://localhost:11434/v1   # Ollama
# OPENAI_BASE_URL=http://localhost:1234/v1    # LM Studio
# OPENAI_MODEL=llama3

# TTS: kokoro | openai | fish_speech | groq
TTS_PROVIDER=kokoro

# Fish Speech (only needed if TTS_PROVIDER=fish_speech or a character uses it)
# FISH_SPEECH_URL=http://localhost:8080
# FISH_SPEECH_VOICE=default

# STT: whisper | groq
STT_PROVIDER=whisper
WHISPER_MODEL=base.en

# Default character (optional — loads on startup)
# DEFAULT_CHARACTER=bella
```

## Characters / Personas

Characters combine a system prompt, voice, and TTS provider. Defined in `backend/config/characters.json`.

Each character specifies its own `tts_provider`, so you can mix Kokoro and Fish Speech characters freely. Kokoro runs inside the backend; Fish Speech requires its own server.

**Switch at runtime:**
- REST: `POST /characters/idea_partner`
- WebSocket: `{"type": "set_character", "character": "idea_partner"}`
- List available: `GET /characters`

**Set a default for the whole session** in `.env`:
```bash
DEFAULT_CHARACTER=idea_partner
```

**Built-in characters:**

| ID | Role | TTS |
|----|------|-----|
| `bella` | Warm, friendly assistant | Kokoro |
| `heart` | Empathetic, emotionally intelligent | Kokoro |
| `adam` | Direct, no-filler answers | Kokoro |
| `emma` | Witty British assistant | Kokoro |
| `george` | Distinguished British gentleman | Kokoro |
| `idea_partner` | Develops and stress-tests ideas | Kokoro |
| `coach` | Accountability-focused coaching | Kokoro |
| `storyteller` | Creative/narrative collaborator | Kokoro |
| `rubber_duck` | Listens, asks clarifying questions | Kokoro |
| `fish_clone` | Example Fish Speech character | Fish Speech |

## MCP Tools

Configure MCP servers in `backend/config/mcp.json`:

```json
{
  "mcpServers": {
    "mist-production": {
      "type": "http",
      "url": "https://example.com/mcp",
      "headers": { "Authorization": "Bearer ${MIST_API_TOKEN}" }
    },
    "filesystem": {
      "command": "npx",
      "args": ["-y", "@modelcontextprotocol/server-filesystem", "/path/to/dir"]
    }
  }
}
```

Use `type: "http"` for Streamable HTTP servers and `command` for local stdio servers.
HTTP URLs and headers support `${VARIABLE}` references from `backend/.env`.
Keep tokens there rather than in `mcp.json`. Tools are shared across conversations.

## API

| Endpoint | Method | Description |
|----------|--------|-------------|
| `/ws` | WebSocket | Audio streaming + chat |
| `/characters` | GET | List characters + current |
| `/characters/{id}` | POST | Switch character |
| `/voices` | GET | List available Kokoro voices |
| `/health` | GET | Provider status |

## Docker

```bash
docker compose up
```

## Architecture

```
Mic → [Client VAD] → WebSocket → Whisper STT → LLM (+ MCP tools) → TTS → Speaker
                                                                      ↑
                                                          Kokoro (in-process) or
                                                          Fish Speech (external)
```

The LLM service boundary is the extension point — swap in LangGraph or any orchestrator later without touching the rest of the pipeline.
