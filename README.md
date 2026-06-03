# Voice Chat

Open-source voice chatbot with swappable STT, LLM, and TTS providers. Always-listening with VAD — no push-to-talk.

## Stack

| Layer | Default | Alternatives |
|-------|---------|--------------|
| STT | Whisper (faster-whisper) | Parakeet |
| LLM | Deepseek / Qwen | Claude, OpenAI, any OpenAI-compatible API |
| TTS | Kokoro | OpenAI TTS |
| Tools | MCP | Any MCP-compatible server |

## Quick Start

### Prerequisites

- Python 3.12 (`brew install python@3.12`)
- Node.js 20+
- An LLM API key (Deepseek, Qwen, OpenAI, or Anthropic)

### Backend

```bash
cd backend
/opt/homebrew/opt/python@3.12/bin/python3.12 -m venv .venv
source .venv/bin/activate
pip install -e ".[kokoro,dev]"
cp .env.example .env
# Edit .env — set at least one LLM API key
python main.py
```

### Frontend

```bash
cd frontend
npm install
npm run dev
```

### Access

- **Same machine:** https://localhost:3000
- **Other devices on network:** https://\<your-ip\>:3000 (accept the self-signed cert warning)

For network access, generate HTTPS certs first:

```bash
cd frontend
mkdir -p certs
openssl req -x509 -newkey rsa:2048 \
  -keyout certs/key.pem -out certs/cert.pem \
  -days 365 -nodes -subj "/CN=voice-assistant" \
  -addext "subjectAltName=IP:<your-ip>,DNS:localhost"
```

## Configuration

All config is via environment variables in `backend/.env`:

```bash
# Pick your LLM provider: deepseek | qwen | openai | anthropic
LLM_PROVIDER=openai
OPENAI_API_KEY=sk-...

# TTS: kokoro | openai
TTS_PROVIDER=kokoro

# STT: whisper
STT_PROVIDER=whisper
WHISPER_MODEL=base.en
```

## MCP Tools

Configure MCP servers in `backend/config/mcp.json`:

```json
{
  "mcpServers": {
    "filesystem": {
      "command": "npx",
      "args": ["-y", "@modelcontextprotocol/server-filesystem", "/path/to/dir"]
    }
  }
}
```

Tools are automatically exposed to the LLM during conversations.

## Docker

```bash
docker compose up
```

## Architecture

```
Mic → [Client VAD] → WebSocket → Whisper STT → LLM (+ MCP tools) → Kokoro TTS → Speaker
```

The LLM service boundary is the extension point — swap in LangGraph or any orchestrator later without touching the rest of the pipeline.
