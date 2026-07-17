"""OpenAI-compatible LLM provider. Works with Deepseek, Qwen, OpenAI, and any compatible API."""

import openai

from app.config import settings

PROVIDER_CONFIGS = {
    "deepseek": {
        "api_key_field": "deepseek_api_key",
        "model_field": "deepseek_model",
        "base_url": "https://api.deepseek.com/v1",
    },
    "qwen": {
        "api_key_field": "qwen_api_key",
        "model_field": "qwen_model",
        "base_url": "https://dashscope.aliyuncs.com/compatible-mode/v1",
    },
    "openai": {
        "api_key_field": "openai_api_key",
        "model_field": "openai_model",
        "base_url_field": "openai_base_url",
    },
    "groq": {
        "api_key_field": "groq_api_key",
        "model_field": "groq_model",
        "base_url": "https://api.groq.com/openai/v1",
    },
}


def create_openai_compatible_client(provider: str) -> tuple[openai.AsyncOpenAI, str]:
    config = PROVIDER_CONFIGS[provider]
    api_key = getattr(settings, config["api_key_field"]) or "not-needed"
    model = getattr(settings, config["model_field"])
    if "base_url_field" in config:
        base_url = getattr(settings, config["base_url_field"])
    else:
        base_url = config["base_url"]
    client = openai.AsyncOpenAI(api_key=api_key, base_url=base_url)
    return client, model
