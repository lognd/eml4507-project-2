from __future__ import annotations

import json
from pathlib import Path
from typing import Any


class DataLogger:
    def __init__(self, path: Path) -> None:
        self.path = path
        self.path.parent.mkdir(parents=True, exist_ok=True)

    def write(self, event: str, **payload: Any) -> None:
        record = {"event": event, **payload}

        with self.path.open("a", encoding="utf-8") as f:
            f.write(json.dumps(record, sort_keys=True) + "\n")

    def read_events(self) -> list[dict[str, Any]]:
        if not self.path.is_file():
            return []

        events: list[dict[str, Any]] = []

        with self.path.open("r", encoding="utf-8") as f:
            for line in f:
                line = line.strip()
                if not line:
                    continue

                try:
                    events.append(json.loads(line))
                except json.JSONDecodeError:
                    # Ignore partial/corrupt final line from interrupted run.
                    continue

        return events

    def latest_checkpoint(self) -> dict[str, Any] | None:
        events = self.read_events()

        for event in reversed(events):
            if event.get("event") in {"iteration", "final"} and event.get("accepted", True):
                if "parameters" in event:
                    return event

        return None