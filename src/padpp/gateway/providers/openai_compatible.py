"""A connector to any model that speaks the OpenAI chat API: OpenAI itself, Azure OpenAI, vLLM,
Ollama, LM Studio, Splash and others. Which one is a matter of settings (see .env.example).

Only the gateway calls it, and only with a prompt that has passed every check. It asks for
structured output: the reply must be JSON in the shape of the schema, which the gateway checks
again. Three choices keep the prompt from going anywhere else:

- Redirects are not followed, so a local server cannot pass the prompt on to a public one.
- Proxy settings in the environment are ignored, so a proxy set for something else never sees
  a prompt.
- An error reply's body is never read, kept or logged: a server may quote the prompt in it.

Errors are fixed words. A server that cannot be reached, is overloaded (429) or failed (5xx),
or a reply that is too slow, raises ConnectionError or TimeoutError, which the gateway tries
again after a wait. Anything else (a wrong key, a redirect, a bad request) would fail again,
so it raises ProviderRefused, which the gateway does not retry.
"""

from typing import Literal
from urllib.parse import urlsplit

import httpx2

from padpp.gateway.providers.base import Reply


class ProviderRefused(Exception):
    """The model's server said no, in a way that trying again will not change."""


class OpenAiCompatible:
    def __init__(
        self,
        name: str,
        zone: Literal["local", "external"],
        base_url: str,
        model: str,
        api_key: str | None,
    ):
        if urlsplit(base_url).scheme not in ("http", "https"):
            raise ValueError("an LLM address must start with http:// or https://")
        self.name = name
        self.zone = zone
        self._url = base_url.rstrip("/") + "/chat/completions"
        self._model = model
        self._key = api_key

    def __repr__(self) -> str:  # never the key
        return f"OpenAiCompatible({self.name!r}, {self.zone!r})"

    def complete(self, prompt: str, schema: dict, timeout: float) -> Reply:
        body = {
            "model": self._model,
            "messages": [{"role": "user", "content": prompt}],
            "response_format": {
                "type": "json_schema",
                "json_schema": {"name": "fields", "schema": schema, "strict": True},
            },
            "temperature": 0,
        }
        headers = {"Authorization": f"Bearer {self._key}"} if self._key else {}
        try:
            with httpx2.Client(follow_redirects=False, trust_env=False, timeout=timeout) as client:
                reply = client.post(self._url, json=body, headers=headers)
        except httpx2.TimeoutException:
            raise TimeoutError("the model did not answer in time") from None
        except httpx2.TransportError:
            raise ConnectionError("the model could not be reached") from None
        except httpx2.HTTPError:
            raise ProviderRefused("the request to the model failed") from None
        status = reply.status_code
        if status == 429 or status >= 500:
            raise ConnectionError(f"the model's server answered {status}")
        if status != 200:
            raise ProviderRefused(f"the model's server answered {status}")
        return _read(reply)


def _read(reply: httpx2.Response) -> Reply:
    """The answer and the token counts. A body out of shape gives an empty answer, which the
    gateway counts as an invalid reply and asks again for."""
    try:
        data = reply.json()
        text = data["choices"][0]["message"]["content"]
        usage = data.get("usage") or {}
    except (ValueError, KeyError, IndexError, TypeError, AttributeError):
        return Reply("", 0, 0)
    if not isinstance(text, str) or not isinstance(usage, dict):
        return Reply("", 0, 0)
    return Reply(text, usage.get("prompt_tokens", 0), usage.get("completion_tokens", 0))
