"""OpenAI-compatible LLM client (stdlib only).

Configuration via environment:
  LLM_BASE_URL  default: https://api.tokenfactory.nebius.com/v1/  (Nebius Token Factory)
  LLM_API_KEY   default: $NEBIUS_API_KEY, else $ASI1_API_KEY (injected in Agentverse hosted agents)
  LLM_MODEL     default: Qwen/Qwen3-30B-A3B-Instruct-2507 (Nebius open model)
                if only ASI1_API_KEY is present, default model is "asi1"
                and base URL defaults to $ASI1_BASE_URL.
  DIGER_AGENT_LLM=stub   deterministic offline stub for tests/demos without a key.
"""

from __future__ import annotations

import json
import os
import urllib.error
import urllib.request

NEBIUS_BASE_URL = "https://api.tokenfactory.nebius.com/v1/"
NEBIUS_DEFAULT_MODEL = "Qwen/Qwen3-30B-A3B-Instruct-2507"
ASI1_BASE_URL = "https://api.asi1.ai/v1/"
# Cloudflare in front of the LLM endpoints blocks the default Python-urllib
# user agent (HTTP 403, error code 1010); send a browser-like one.
LLM_USER_AGENT = (
    "Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 "
    "(KHTML, like Gecko) Chrome/126.0 Safari/537.36 DigerAgent/0.1"
)


class LLMError(RuntimeError):
    pass


class LLMClient:
    def __init__(self, base_url=None, api_key=None, model=None, timeout=120):
        self.stub = os.environ.get("DIGER_AGENT_LLM", "").lower() == "stub"
        asi1_key = os.environ.get("ASI1_API_KEY")
        self.api_key = (
            api_key
            or os.environ.get("LLM_API_KEY")
            or os.environ.get("NEBIUS_API_KEY")
            or asi1_key
        )
        if base_url or os.environ.get("LLM_BASE_URL"):
            self.base_url = base_url or os.environ["LLM_BASE_URL"]
        elif os.environ.get("NEBIUS_API_KEY"):
            self.base_url = NEBIUS_BASE_URL
        elif asi1_key:
            self.base_url = os.environ.get("ASI1_BASE_URL") or ASI1_BASE_URL
        else:
            self.base_url = NEBIUS_BASE_URL
        if model or os.environ.get("LLM_MODEL"):
            self.model = model or os.environ["LLM_MODEL"]
        elif self.base_url == NEBIUS_BASE_URL:
            self.model = NEBIUS_DEFAULT_MODEL
        else:
            self.model = "asi1"
        if not self.base_url.endswith("/"):
            self.base_url += "/"
        self.timeout = timeout

    @property
    def configured(self) -> bool:
        return self.stub or bool(self.api_key)

    def describe(self) -> str:
        if self.stub:
            return "stub (offline test mode)"
        return f"{self.model} @ {self.base_url}"

    def chat(self, system: str, user: str, max_tokens: int = 2048) -> str:
        if self.stub:
            return _stub_chat(system, user)
        if not self.api_key:
            raise LLMError(
                "No LLM API key configured. Set NEBIUS_API_KEY (Nebius Token Factory) "
                "or LLM_API_KEY/LLM_BASE_URL/LLM_MODEL. See .env.example."
            )
        payload = {
            "model": self.model,
            "messages": [
                {"role": "system", "content": system},
                {"role": "user", "content": user},
            ],
            "max_tokens": max_tokens,
            "temperature": 0.1,
        }
        req = urllib.request.Request(
            self.base_url + "chat/completions",
            data=json.dumps(payload).encode("utf-8"),
            headers={
                "Authorization": f"Bearer {self.api_key}",
                "Content-Type": "application/json",
                "User-Agent": LLM_USER_AGENT,
            },
            method="POST",
        )
        try:
            with urllib.request.urlopen(req, timeout=self.timeout) as resp:
                data = json.loads(resp.read().decode("utf-8"))
        except urllib.error.HTTPError as e:
            body = e.read().decode("utf-8", "replace")[:500]
            raise LLMError(f"LLM HTTP {e.code}: {body}") from e
        except urllib.error.URLError as e:
            raise LLMError(f"LLM connection failed: {e.reason}") from e
        try:
            return data["choices"][0]["message"]["content"]
        except (KeyError, IndexError, TypeError) as e:
            raise LLMError(f"Unexpected LLM response shape: {str(data)[:300]}") from e

    def chat_json(self, system: str, user: str, max_tokens: int = 2048):
        """Chat and parse the reply as JSON (tolerates code fences / prose around it)."""
        text = self.chat(system, user, max_tokens=max_tokens)
        return extract_json(text)


def extract_json(text: str):
    text = text.strip()
    if text.startswith("```"):
        text = text.strip("`")
        if text.lower().startswith("json"):
            text = text[4:]
        text = text.strip()
    try:
        return json.loads(text)
    except json.JSONDecodeError:
        pass
    # Find the outermost {...} or [...] span.
    for open_ch, close_ch in (("{", "}"), ("[", "]")):
        start = text.find(open_ch)
        end = text.rfind(close_ch)
        if start != -1 and end > start:
            try:
                return json.loads(text[start : end + 1])
            except json.JSONDecodeError:
                continue
    raise LLMError(f"LLM did not return valid JSON: {text[:300]}")


def _stub_chat(system: str, user: str) -> str:
    """Deterministic offline stub: enough to exercise the full pipeline in tests."""
    if "PLAN" in system:
        return json.dumps(
            {
                "queries": ["قائمة جامعات مصر", "جامعات مصر الحكومية"],
                "fields": ["name", "city", "founded"],
                "max_rows": 10,
            },
            ensure_ascii=False,
        )
    if "EXTRACT" in system:
        # Pull the first source URL out of the prompt and emit two sample rows
        # anchored to it, so tests can assert source attribution wiring.
        url = ""
        for token in user.split():
            if token.startswith("https://"):
                url = token.strip()
                break
        return json.dumps(
            {
                "rows": [
                    {"name": "جامعة القاهرة", "city": "الجيزة", "founded": "1908",
                     "source_url": url},
                    {"name": "جامعة الإسكندرية", "city": "الإسكندرية", "founded": "1938",
                     "source_url": url},
                ]
            },
            ensure_ascii=False,
        )
    return "stub reply"
