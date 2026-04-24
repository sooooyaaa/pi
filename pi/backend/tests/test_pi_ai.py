from __future__ import annotations

import json
import unittest
from unittest.mock import patch

import httpx

from backend.app.pi_ai import (
    ModelConfig,
    ModelMessage,
    OpenAIChatModel,
    PiAIConfigError,
    ToolCall,
    ToolDefinition,
    ToolFunction,
)


class PiAITests(unittest.TestCase):
    def test_model_config_reads_environment(self) -> None:
        with patch.dict(
            "os.environ",
            {
                "OPENAI_API_KEY": "test-key",
                "OPENAI_BASE_URL": "https://example.com/v1",
                "MODEL_NAME": "gpt-test",
            },
            clear=False,
        ):
            config = ModelConfig.from_env()

        self.assertEqual(config.api_key, "test-key")
        self.assertEqual(config.base_url, "https://example.com/v1")
        self.assertEqual(config.model_name, "gpt-test")

    def test_model_config_requires_key_and_model(self) -> None:
        with patch.dict(
            "os.environ",
            {
                "OPENAI_API_KEY": "",
                "MODEL_NAME": "",
            },
            clear=False,
        ):
            with self.assertRaises(PiAIConfigError):
                ModelConfig.from_env()

    def test_generate_parses_assistant_message(self) -> None:
        def handler(request: httpx.Request) -> httpx.Response:
            self.assertEqual(request.url, httpx.URL("https://api.openai.com/v1/chat/completions"))
            payload = json.loads(request.content.decode("utf-8"))
            self.assertEqual(payload["model"], "gpt-test")
            self.assertEqual(payload["messages"][0]["role"], "user")

            return httpx.Response(
                200,
                json={
                    "id": "chatcmpl_123",
                    "choices": [
                        {
                            "finish_reason": "stop",
                            "message": {
                                "role": "assistant",
                                "content": "Hello from the model layer.",
                            },
                        }
                    ],
                    "usage": {
                        "prompt_tokens": 12,
                        "completion_tokens": 4,
                        "total_tokens": 16,
                    },
                },
            )

        client = httpx.Client(transport=httpx.MockTransport(handler))
        model = OpenAIChatModel(
            config=ModelConfig(api_key="test-key", model_name="gpt-test"),
            http_client=client,
        )

        result = model.generate([ModelMessage(role="user", content="Say hello")])

        self.assertEqual(result.message.role, "assistant")
        self.assertEqual(result.message.content, "Hello from the model layer.")
        self.assertEqual(result.finish_reason, "stop")
        self.assertEqual(result.usage.total_tokens, 16)
        self.assertEqual(result.tool_calls, [])

    def test_generate_parses_tool_calls(self) -> None:
        def handler(request: httpx.Request) -> httpx.Response:
            payload = json.loads(request.content.decode("utf-8"))
            self.assertEqual(payload["tools"][0]["function"]["name"], "read")

            return httpx.Response(
                200,
                json={
                    "choices": [
                        {
                            "finish_reason": "tool_calls",
                            "message": {
                                "role": "assistant",
                                "content": None,
                                "tool_calls": [
                                    {
                                        "id": "call_1",
                                        "type": "function",
                                        "function": {
                                            "name": "read",
                                            "arguments": "{\"path\":\"README.md\"}",
                                        },
                                    }
                                ],
                            },
                        }
                    ]
                },
            )

        client = httpx.Client(transport=httpx.MockTransport(handler))
        model = OpenAIChatModel(
            config=ModelConfig(api_key="test-key", model_name="gpt-test"),
            http_client=client,
        )

        tools = [
            ToolDefinition(
                function=ToolFunction(
                    name="read",
                    description="Read a file from the repository.",
                    parameters={"type": "object", "properties": {"path": {"type": "string"}}},
                )
            )
        ]

        result = model.generate([ModelMessage(role="user", content="Read the README.")], tools=tools)

        self.assertEqual(result.finish_reason, "tool_calls")
        self.assertEqual(result.tool_calls, [ToolCall(id="call_1", name="read", arguments='{"path":"README.md"}')])
