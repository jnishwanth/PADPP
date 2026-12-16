"""The demo LLM: the mock, which answers nothing, but it keeps every prompt it is sent.

Off by default; PADPP_DEMO_LLM=1 turns it on for the zones that have no real model set up. It
lets a reviewer see what the gateway sends, without a model: each prompt is one JSON line in
data/demo_llm_prompts.jsonl, which the service empties at every start.

A prompt reaches a provider only after cleaning and the final scan, so this file holds what a
real provider would have been sent, and nothing more. Still, it is a copy kept on disk that
erasure does not reach: use the demo with the synthetic samples only.
"""

import json
from datetime import UTC, datetime
from pathlib import Path

from padpp.gateway.providers.base import Reply
from padpp.gateway.providers.mock import MockProvider

DEMO_FILE = "demo_llm_prompts.jsonl"


class RecordingMock(MockProvider):
    name = "demo"

    def __init__(self, zone: str, folder: Path):
        super().__init__(zone)
        self.folder = Path(folder)

    def complete(self, prompt: str, schema: dict, timeout: float) -> Reply:
        line = {
            "at": datetime.now(UTC).strftime("%Y-%m-%dT%H:%M:%SZ"),
            "zone": self.zone,
            "fields": list(schema["properties"]),
            "prompt": prompt,
        }
        self.folder.mkdir(parents=True, exist_ok=True)
        with (self.folder / DEMO_FILE).open("a", encoding="utf-8") as kept:
            kept.write(json.dumps(line, ensure_ascii=False) + "\n")
        return super().complete(prompt, schema, timeout)
