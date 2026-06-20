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
    openai_api_key: str = ""
    openai_model: str = "gpt-4o"
    openai_base_url: str = "https://api.openai.com/v1"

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

    # Characters / Personas
    characters_path: str = "./config/characters.json"
    default_character: str = ""

    # System prompt (fallback when no character is active)
    system_prompt: str = "You are a helpful voice assistant. Keep responses concise and conversational."

    model_config = {"env_file": ".env", "env_file_encoding": "utf-8", "extra": "ignore"}


settings = Settings()
