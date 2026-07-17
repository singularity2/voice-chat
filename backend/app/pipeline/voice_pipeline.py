"""Voice pipeline: wires STT → LLM (with MCP tools) → TTS.

Hand-rolled orchestration (no Pipecat/LiveKit); the turn loop and barge-in live
in app/server.py's WebSocket handler.
"""

import asyncio
import json
import logging
from typing import AsyncIterator

import numpy as np
from faster_whisper import WhisperModel

from app.config import settings
from app.mcp.client import MCPManager
from app.providers.llm.openai_compatible import create_openai_compatible_client

logger = logging.getLogger(__name__)


class VoicePipeline:
    def __init__(self, mcp_manager: MCPManager):
        self.mcp = mcp_manager
        self.whisper: WhisperModel | None = None
        self.llm_client = None
        self.llm_model = None
        self._tools_provider = None

    async def start(self):
        if settings.stt_provider == "whisper":
            from app.providers.stt.whisper import create_whisper_model
            self.whisper = create_whisper_model()
        elif settings.stt_provider == "groq":
            from app.providers.stt import groq_stt  # lazy-validates API key on first call
            logger.info("STT provider: Groq")

        if settings.llm_provider == "anthropic":
            import anthropic
            if not settings.anthropic_api_key:
                logger.error("ANTHROPIC_API_KEY not set — LLM calls will fail")
            self.llm_client = anthropic.AsyncAnthropic(api_key=settings.anthropic_api_key)
            self.llm_model = settings.anthropic_model
        else:
            try:
                self.llm_client, self.llm_model = create_openai_compatible_client(
                    settings.llm_provider
                )
            except ValueError as e:
                logger.error(str(e))
                self.llm_client = None
                self.llm_model = settings.llm_provider

        logger.info(
            f"Pipeline started: STT={settings.stt_provider}, "
            f"LLM={settings.llm_provider}/{self.llm_model}, "
            f"TTS={settings.tts_provider}"
        )

    @staticmethod
    def new_history() -> list[dict]:
        """Build a fresh conversation history for a new session."""
        return [{"role": "system", "content": settings.system_prompt}]

    async def transcribe(self, audio_data: bytes, sample_rate: int = 16000) -> str:
        if settings.stt_provider == "groq":
            from app.providers.stt.groq_stt import transcribe as groq_transcribe
            return await groq_transcribe(audio_data, sample_rate)

        loop = asyncio.get_event_loop()
        return await loop.run_in_executor(None, self._transcribe_whisper, audio_data)

    def _transcribe_whisper(self, audio_data: bytes) -> str:
        audio_array = np.frombuffer(audio_data, dtype=np.int16).astype(np.float32) / 32768.0
        segments, _ = self.whisper.transcribe(audio_array, language="en")
        return " ".join(seg.text for seg in segments).strip()

    async def generate_response(self, user_text: str, history: list[dict], tools_provider=None) -> AsyncIterator[str]:
        if not self.llm_client:
            yield "[LLM not configured — set API key in .env]"
            return

        history.append({"role": "user", "content": user_text})
        self._tools_provider = tools_provider
        tools = tools_provider.get_tools() if tools_provider else None

        if settings.llm_provider == "anthropic":
            async for chunk in self._generate_anthropic(history, tools):
                yield chunk
        else:
            async for chunk in self._generate_openai_compatible(history, tools):
                yield chunk

    async def _generate_openai_compatible(self, history: list[dict], tools: list[dict] | None) -> AsyncIterator[str]:
        kwargs = {
            "model": self.llm_model,
            "messages": history,
            "stream": True,
        }
        if tools:
            kwargs["tools"] = tools

        full_response = ""
        tool_calls_buffer = {}

        stream = await self.llm_client.chat.completions.create(**kwargs)

        async for chunk in stream:
            delta = chunk.choices[0].delta if chunk.choices else None
            if not delta:
                continue

            if delta.content:
                full_response += delta.content
                yield delta.content

            if delta.tool_calls:
                for tc in delta.tool_calls:
                    idx = tc.index
                    if idx not in tool_calls_buffer:
                        tool_calls_buffer[idx] = {"id": tc.id or "", "name": "", "arguments": ""}
                    if tc.function:
                        if tc.function.name:
                            tool_calls_buffer[idx]["name"] = tc.function.name
                        if tc.function.arguments:
                            tool_calls_buffer[idx]["arguments"] += tc.function.arguments
                    if tc.id:
                        tool_calls_buffer[idx]["id"] = tc.id

        if tool_calls_buffer:
            assistant_msg = {"role": "assistant", "content": full_response or None, "tool_calls": [
                {
                    "id": tc["id"],
                    "type": "function",
                    "function": {"name": tc["name"], "arguments": tc["arguments"]},
                }
                for tc in tool_calls_buffer.values()
            ]}
            history.append(assistant_msg)

            for tc in tool_calls_buffer.values():
                try:
                    args = json.loads(tc["arguments"]) if tc["arguments"] else {}
                    result = await self._tools_provider.call_tool(tc["name"], args)
                except Exception as e:
                    result = f"Error calling tool: {e}"

                history.append({
                    "role": "tool",
                    "tool_call_id": tc["id"],
                    "content": result,
                })

            async for chunk in self._generate_openai_compatible(history, tools=None):
                yield chunk
        else:
            history.append({"role": "assistant", "content": full_response})

    async def _generate_anthropic(self, history: list[dict], tools: list[dict] | None) -> AsyncIterator[str]:
        import anthropic

        messages = [m for m in history if m["role"] != "system"]
        system_prompt = next(
            (m["content"] for m in history if m["role"] == "system"),
            settings.system_prompt,
        )

        kwargs = {
            "model": self.llm_model,
            "max_tokens": 1024,
            "system": system_prompt,
            "messages": messages,
        }
        if tools:
            kwargs["tools"] = [
                {
                    "name": t["function"]["name"],
                    "description": t["function"]["description"],
                    "input_schema": t["function"]["parameters"],
                }
                for t in tools
            ]

        full_response = ""
        async with self.llm_client.messages.stream(**kwargs) as stream:
            async for text in stream.text_stream:
                full_response += text
                yield text

        history.append({"role": "assistant", "content": full_response})
