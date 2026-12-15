"""The default LLM: it answers "not found" for every field and sends nothing anywhere.

It lets the whole service run without a model or a key. It never invents an answer, so the
rules' results are what come out.
"""

import json

from padpp.gateway.providers.base import Reply


class MockProvider:
    name = "mock"

    def __init__(self, zone: str):
        self.zone = zone

    def complete(self, prompt: str, schema: dict, timeout: float) -> Reply:
        return Reply(json.dumps(dict.fromkeys(schema["properties"])), 0, 0)
