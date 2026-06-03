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

    # TTS
    tts_provider: str = "kokoro"
    kokoro_model: str = "kokoro-v0"
    kokoro_voice: str = "af_bella"

    # MCP
    mcp_config_path: str = "./config/mcp.json"

    # System prompt
    system_prompt: str = "You are a helpful voice assistant. Keep responses concise and conversational."

    model_config = {"env_file": ".env", "env_file_encoding": "utf-8", "extra": "ignore"}


settings = Settings()
