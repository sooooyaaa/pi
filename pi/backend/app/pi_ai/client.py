from __future__ import annotations

import os
from typing import Any, Protocol, Sequence

import httpx
from pydantic import BaseModel, Field

from .types import GenerateResult, ModelMessage, TokenUsage, ToolCall, ToolDefinition


class PiAIError(RuntimeError):
    pass


class PiAIConfigError(PiAIError):
    pass


class PiAIRequestError(PiAIError):
    pass


class PiAIResponseError(PiAIError):
    pass


class ModelProvider(Protocol):
    def generate(self, messages: Sequence[ModelMessage], tools: Sequence[ToolDefinition] | None = None) -> GenerateResult:
        ...


class ModelConfig(BaseModel):
    api_key: str
    model_name: str
    base_url: str = Field(default="https://api.openai.com/v1")
    timeout_seconds: float = Field(default=60.0)

    @classmethod
    def from_env(cls) -> "ModelConfig":
        api_key = os.getenv("OPENAI_API_KEY", "").strip()
        model_name = os.getenv("MODEL_NAME", "").strip()
        base_url = os.getenv("OPENAI_BASE_URL", "https://api.openai.com/v1").strip() or "https://api.openai.com/v1"

        if not api_key:
            raise PiAIConfigError("OPENAI_API_KEY is required to initialize the model provider.")
        if not model_name:
            raise PiAIConfigError("MODEL_NAME is required to initialize the model provider.")

        return cls(api_key=api_key, model_name=model_name, base_url=base_url.rstrip("/"))

    @property
    def chat_completions_url(self) -> str:
        if self.base_url.endswith("/chat/completions"):
            return self.base_url
        return f"{self.base_url}/chat/completions"


class OpenAIChatModel(ModelProvider):
    def __init__(
        self,
        config: ModelConfig | None = None,
        http_client: httpx.Client | None = None,
    ) -> None:
        self.config = config or ModelConfig.from_env()
        self._owns_client = http_client is None
        self.http_client = http_client or httpx.Client(timeout=self.config.timeout_seconds)

    def close(self) -> None:
        if self._owns_client:
            self.http_client.close()

    def generate(self, messages: Sequence[ModelMessage], tools: Sequence[ToolDefinition] | None = None) -> GenerateResult:
        if not messages:
            raise PiAIRequestError("generate() requires at least one message.")

        payload: dict[str, Any] = {
            "model": self.config.model_name,
            "messages": [self._serialize_message(message) for message in messages],
        }
        if tools:
            payload["tools"] = [tool.model_dump(mode="json", exclude_none=True) for tool in tools]

        headers = {
            "Authorization": f"Bearer {self.config.api_key}",
            "Content-Type": "application/json",
        }

        try:
            response = self.http_client.post(
                self.config.chat_completions_url,
                json=payload,
                headers=headers,
            )
        except httpx.HTTPError as exc:
            raise PiAIRequestError(f"Request to the model provider failed: {exc}") from exc

        if response.status_code >= 400:
            raise PiAIRequestError(self._build_error_message(response))

        try:
            data = response.json()
        except ValueError as exc:
            raise PiAIResponseError("Model provider returned invalid JSON.") from exc

        return self._parse_generate_result(data)

    def _serialize_message(self, message: ModelMessage) -> dict[str, Any]:
        payload: dict[str, Any] = {
            "role": message.role,
            "content": message.content,
        }

        if message.name:
            payload["name"] = message.name
        if message.role == "tool":
            if not message.tool_call_id:
                raise PiAIRequestError("Tool messages require tool_call_id.")
            payload["tool_call_id"] = message.tool_call_id
        if message.tool_calls:
            payload["tool_calls"] = [
                {
                    "id": call.id,
                    "type": call.type,
                    "function": {
                        "name": call.name,
                        "arguments": call.arguments,
                    },
                }
                for call in message.tool_calls
            ]

        return payload

    def _parse_generate_result(self, data: dict[str, Any]) -> GenerateResult:
        choices = data.get("choices")
        if not isinstance(choices, list) or not choices:
            raise PiAIResponseError("Model provider returned no choices.")

        first_choice = choices[0]
        message_payload = first_choice.get("message")
        if not isinstance(message_payload, dict):
            raise PiAIResponseError("Model provider returned an invalid assistant message.")

        tool_calls = self._parse_tool_calls(message_payload.get("tool_calls"))
        message = ModelMessage(
            role="assistant",
            content=message_payload.get("content"),
            tool_calls=tool_calls,
        )

        usage_payload = data.get("usage", {})
        usage = TokenUsage(
            prompt_tokens=usage_payload.get("prompt_tokens"),
            completion_tokens=usage_payload.get("completion_tokens"),
            total_tokens=usage_payload.get("total_tokens"),
        )

        return GenerateResult(
            message=message,
            tool_calls=tool_calls,
            finish_reason=first_choice.get("finish_reason"),
            usage=usage,
            raw_response=data,
        )

    def _parse_tool_calls(self, payload: Any) -> list[ToolCall]:
        if not isinstance(payload, list):
            return []

        parsed: list[ToolCall] = []
        for item in payload:
            if not isinstance(item, dict):
                continue
            function_payload = item.get("function", {})
            if not isinstance(function_payload, dict):
                continue
            parsed.append(
                ToolCall(
                    id=str(item.get("id", "")),
                    type="function",
                    name=str(function_payload.get("name", "")),
                    arguments=str(function_payload.get("arguments", "")),
                )
            )
        return parsed

    def _build_error_message(self, response: httpx.Response) -> str:
        try:
            payload = response.json()
        except ValueError:
            payload = None

        if isinstance(payload, dict):
            error_payload = payload.get("error")
            if isinstance(error_payload, dict):
                message = error_payload.get("message")
                if isinstance(message, str) and message.strip():
                    return f"Model provider returned HTTP {response.status_code}: {message}"

        return f"Model provider returned HTTP {response.status_code}: {response.text.strip()}"
