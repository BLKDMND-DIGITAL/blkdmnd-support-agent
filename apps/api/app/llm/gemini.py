"""Gemini (free tier) text client. Only constructed when GEMINI_API_KEY is set."""
from typing import Any

from .base import LLMError, LLMResult, RateLimited, ToolCall


class GeminiLLM:
    def __init__(self, api_key: str, model: str) -> None:
        from google import genai

        self.client = genai.Client(api_key=api_key)
        self.name = model

    async def generate(self, system: str, prompt: str,
                       tools: list[dict[str, Any]] | None = None) -> LLMResult:
        from google.genai import errors, types

        cfg = types.GenerateContentConfig(
            system_instruction=system,
            temperature=0.2,
            tools=[types.Tool(function_declarations=tools)] if tools else None,  # type: ignore[arg-type]
            automatic_function_calling=types.AutomaticFunctionCallingConfig(disable=True),
        )
        try:
            r = await self.client.aio.models.generate_content(model=self.name, contents=prompt,
                                                              config=cfg)
        except errors.APIError as e:
            if e.code == 429:
                raise RateLimited(str(e)) from e
            raise LLMError(f"gemini error {e.code}") from e
        except Exception as e:
            # e.g. SDK schema ValidationError on tool declarations
            raise LLMError(f"gemini client error: {type(e).__name__}") from e
        usage = r.usage_metadata
        calls = [ToolCall(fc.name or "", dict(fc.args or {})) for fc in (r.function_calls or [])]
        return LLMResult(
            text=r.text or "" if not calls else "",
            input_tokens=(usage.prompt_token_count or 0) if usage else 0,
            output_tokens=(usage.candidates_token_count or 0) if usage else 0,
            model=self.name,
            tool_calls=calls,
        )
