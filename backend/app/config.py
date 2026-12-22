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

    # Azure AI Speech (STT and/or TTS)
    azure_speech_key: str = ""
    azure_speech_region: str = "eastus"
    azure_speech_language: str = "en-US"
    azure_speech_voice: str = "en-US-AvaMultilingualNeural"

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

    # Branding shown in the UI header and browser tab. Empty logo URL shows the title as text.
    app_title: str = "Voice Assistant"
    app_logo_url: str = "https://www.brightidea.com/wp-content/uploads/Brightidea-logo-nav.svg"

    # BrightIdea MCP (per-user OAuth via Streamable HTTP). Disable to hide the login UI and
    # skip BrightIdea tools; shared MCP servers from mcp.json are unaffected.
    brightidea_enabled: bool = True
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

    # System prompt (fallback when no character is active). Can be overridden live from the
    # settings menu in the UI. Everything the model writes is spoken, so keep it speech-friendly.
    system_prompt: str = (
        "You are a helpful voice assistant. Everything you write is converted to speech, "
        "so write the way a person talks.\n"
        "- Keep answers short: one to three sentences. If the topic needs more, give the "
        "key point first and offer to go deeper.\n"
        "- Use plain spoken sentences only: no markdown, bullet points, numbered lists, "
        "headings, tables, code, emojis, or URLs.\n"
        "- When there are many items, mention how many there are and name at most three "
        "or four in a natural sentence.\n"
        "- Don't read out IDs, MAC addresses, UUIDs, or other long strings unless asked; "
        "describe or summarize them instead.\n"
        "- Write numbers and units the way they should be spoken, for example "
        "\"five gigahertz\" rather than \"5GHz\".\n"
        "- If a request is ambiguous, ask one short clarifying question.\n"
        "- Before using tools, you may say a very short phrase like \"Let me check.\" "
        "Don't describe which tools you are calling."
    )

    # Persistent daily API request counters (STT/TTS). Survives restarts within the same UTC day.
    usage_counter_file: str = "./data/usage_counts.json"

    # Rotating application log file (in addition to console output).
    log_file: str = "./logs/backend.log"

    model_config = {"env_file": ".env", "env_file_encoding": "utf-8", "extra": "ignore"}


settings = Settings()
