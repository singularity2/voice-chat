from pydantic_settings import BaseSettings


class Settings(BaseSettings):
    host: str = "0.0.0.0"
    port: int = 8765

    # STT
    stt_provider: str = "whisper"
    whisper_model: str = "base.en"

    # LLM
    llm_provider: str = "deepseek"
    deepseek_api_key: str = ""
    deepseek_model: str = "deepseek-chat"
    qwen_api_key: str = ""
    qwen_model: str = "qwen-turbo"
    anthropic_api_key: str = ""
    anthropic_model: str = "claude-sonnet-4-20250514"
    bedrock_model: str = "us.anthropic.claude-sonnet-4-6"
    openai_api_key: str = ""
    openai_model: str = "gpt-4o"
    openai_base_url: str = "https://api.openai.com/v1"
    groq_api_key: str = ""
    groq_model: str = "llama-3.3-70b-versatile"
    groq_max_completion_tokens: int = 256
    groq_stt_model: str = "whisper-large-v3-turbo"
    groq_stt_daily_limit: int = 2000
    groq_tts_model: str = "canopylabs/orpheus-v1-english"
    groq_tts_daily_limit: int = 2000
    groq_tts_voice: str = "austin"

    # TTS
    tts_provider: str = "kokoro"
    kokoro_model: str = "kokoro-v0"
    kokoro_voice: str = "af_bella"
    fish_speech_url: str = "http://localhost:8080"
    fish_speech_voice: str = "default"
    # Directory holding Fish Speech voice-clone reference audio for characters with reference_audio set.
    fish_speech_voices_dir: str = "./config/voices/fish"
    # Max seconds the startup warmup synthesis may take before logging a slow/CPU warning.
    fish_speech_warmup_max_seconds: float = 3.0
    f5_voice: str = ""
    f5_voices_dir: str = "./config/voices/f5"

    # MCP
    mcp_config_path: str = "./config/mcp.json"

    # BrightIdea MCP (per-user OAuth via Streamable HTTP)
    brightidea_mcp_url: str = "https://mcp.brightidea.com/mcp"
    brightidea_oauth_scope: str = "mcp mcp:read mcp:write mcp:admin mcp:delete mcp:bulk"
    # Public origin the browser uses to reach this app (for the OAuth redirect URI).
    # In dev this is the vite frontend origin, which proxies /oauth/* to the backend.
    public_base_url: str = "https://localhost:3000"
    # Session cookie used to bind a browser to its per-user OAuth tokens.
    session_cookie_name: str = "vc_sid"
    session_cookie_secure: bool = True

    # Characters / Personas
    characters_path: str = "./config/characters.json"
    default_character: str = ""

    # System prompt (fallback when no character is active)
    system_prompt: str = "You are a helpful voice assistant. Keep responses concise and conversational."

    # Persistent daily API request counters (STT/TTS). Survives restarts within the same UTC day.
    usage_counter_file: str = "./data/usage_counts.json"

    # Rotating application log file (in addition to console output).
    log_file: str = "./logs/backend.log"

    model_config = {"env_file": ".env", "env_file_encoding": "utf-8", "extra": "ignore"}


settings = Settings()
