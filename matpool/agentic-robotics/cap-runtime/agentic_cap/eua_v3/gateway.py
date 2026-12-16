"""OpenAI-compatible tool transport. Keep authentication outside model messages and logs."""
import os
import time
from urllib.parse import urlsplit
import requests


class GatewayError(RuntimeError):
    pass


class Gateway:
    def __init__(self, model=None):
        self.model = model or os.getenv("EUA_MODEL") or "gpt-5.6-terra"
        base = (os.getenv("EUA_API_BASE") or os.getenv("OPENAI_BASE_URL", "")).rstrip("/")
        self.key = os.getenv("EUA_API_KEY") or os.getenv("OPENAI_API_KEY")
        if not self.key or urlsplit(base).scheme != "https" or not urlsplit(base).hostname:
            raise GatewayError("Configure EUA_API_BASE (HTTPS) and EUA_API_KEY")
        self.url = base + "/chat/completions"
        self.calls = []

    def call(self, messages, tools):
        # Retry only the model request, never repeat an executed scene edit.
        for attempt in range(2):
            try:
                return self._request(messages, tools)
            except GatewayError as exc:
                if attempt or str(exc) not in {"ConnectionError","ConnectTimeout","HTTP 502","HTTP 503","HTTP 504"}:
                    raise
                time.sleep(1)

    def _request(self, messages, tools):
        limit = "max_completion_tokens" if self.model.lower().startswith("gpt-") else "max_tokens"
        payload = dict(model=self.model, messages=messages, tools=tools, tool_choice="auto")
        payload[limit] = 2400
        start = time.monotonic()
        stats = {}
        self.calls.append(stats)
        try:
            response = requests.post(self.url, headers={"Authorization": "Bearer " + self.key},
                                     json=payload, timeout=(10, 90), allow_redirects=False)
            stats["status"] = response.status_code
            if response.status_code != 200:
                raise GatewayError(f"HTTP {response.status_code}")
            obj = response.json()
            stats["tokens"] = obj.get("usage", {}).get("total_tokens")
            stats["reported_model"] = obj.get("model")
            choice = obj["choices"][0]
            if choice.get("finish_reason") == "length":
                raise GatewayError("Completion truncated")
            return choice["message"].get("tool_calls") or []
        except (requests.RequestException, ValueError, KeyError, IndexError, TypeError, AttributeError) as exc:
            raise GatewayError(type(exc).__name__) from None
        finally:
            stats["seconds"] = round(time.monotonic() - start, 3)
