"""Save each model conversation as one JSON line, for fine-tuning later.

A line is written when a conversation ends, so each assistant turn is in the file once. It holds the messages in the
OpenAI chat format, the tools the model was offered, and how the conversation ended. label adds a line that grades a
conversation after the fact, for example with a challenge score. export writes the strict fine-tuning file: only
messages and tools, from the conversations that a test keeps.
"""

import json
import os
import threading
import time
import uuid
from pathlib import Path
from typing import Any, Callable

Message = dict[str, Any]
Call = dict[str, Any]
Line = dict[str, Any]

locks: dict[Path, threading.Lock] = {}
locks_lock = threading.Lock()


def openai_messages(messages: list[Message]) -> list[Message]:
    """Our messages in the OpenAI chat format: images become image parts, tool calls carry JSON text arguments."""
    sent = []
    for m in messages:
        one: Message = {"role": m["role"], "content": m["content"]}
        if m.get("images"):
            one["content"] = [
                {"type": "text", "text": m["content"]},
                *(
                    {"type": "image_url", "image_url": {"url": f"data:image/png;base64,{image}"}}
                    for image in m["images"]
                ),
            ]
        if m.get("calls"):
            one["tool_calls"] = [
                {
                    "id": c["id"],
                    "type": "function",
                    "function": {
                        "name": c["name"],
                        "arguments": c["args"] if isinstance(c["args"], str) else json.dumps(c["args"]),
                    },
                }
                for c in m["calls"]
            ]
        if m.get("tool"):
            one["tool_call_id"] = m["id"]
        sent.append(one)
    return sent


class TrainingLog:
    """One JSONL file. Each line is written with a single append, under one lock per file for all logs in this process."""

    def __init__(self, path: str | Path) -> None:
        self.path = Path(path).resolve()
        with locks_lock:
            self.lock = locks.setdefault(self.path, threading.Lock())

    def _append(self, line: Line) -> None:
        data = (json.dumps(line, ensure_ascii=False, default=str) + "\n").encode("utf-8")
        with self.lock:
            self.path.parent.mkdir(parents=True, exist_ok=True)
            handle = os.open(
                self.path, os.O_WRONLY | os.O_APPEND | os.O_CREAT | getattr(os, "O_BINARY", 0), 0o644
            )
            try:
                while data:
                    data = data[os.write(handle, data) :]
            finally:
                os.close(handle)

    def save(
        self, model: str, messages: list[Message], tools: list[dict[str, Any]], outcome: dict[str, Any]
    ) -> str:
        """Save one whole conversation and how it ended. Returns its id, for label."""
        conversation = uuid.uuid4().hex[:16]
        self._append(
            {
                "conversation": conversation,
                "time": time.time(),
                "model": model,
                "outcome": outcome,
                "messages": openai_messages(messages),
                "tools": tools,
            }
        )
        return conversation

    def label(self, conversation: str, outcome: dict[str, Any]) -> None:
        """Grade a saved conversation, for example with the score of the workflow it wrote."""
        self._append({"conversation": conversation, "time": time.time(), "label": outcome})

    def lines(self) -> list[Line]:
        """The conversations, each with its labels merged into its outcome."""
        if not self.path.exists():
            return []
        found, labels = [], {}
        for text in self.path.read_text(encoding="utf-8").splitlines():
            line = json.loads(text)
            if "label" in line:
                labels.setdefault(line["conversation"], {}).update(line["label"])
            else:
                found.append(line)
        return [
            {**line, "outcome": {**line["outcome"], **labels.get(line["conversation"], {})}} for line in found
        ]

    def export(
        self, target: str | Path, keep: Callable[[dict[str, Any]], bool] = lambda outcome: True
    ) -> int:
        """Write the fine-tuning file: only messages and tools, for the conversations whose outcome keep accepts."""
        kept = [line for line in self.lines() if keep(line["outcome"])]
        Path(target).write_text(
            "".join(
                json.dumps({"messages": line["messages"], "tools": line["tools"]}, ensure_ascii=False) + "\n"
                for line in kept
            ),
            encoding="utf-8",
        )
        return len(kept)
