"""The log: one JSON line for each model call, tool call, node and run, in one file a day.

start says where the files go. Nothing is written before that, so code that only imports the package leaves no files.
A line has time, event, seconds and error, the facts of the event, and the run or conversation it belongs to.
Images are never written, and long values are cut. summary adds up the lines, for the command log.
"""

import json
import sys
import time
from contextlib import contextmanager
from contextvars import ContextVar
from pathlib import Path
from types import MappingProxyType
from typing import Any, Iterable, Iterator, Mapping

from .json_lines import append, read
from .roles import TextEnum
from .scope import plain

Facts = dict[str, Any]
longest_value = 2000  # characters of one value in a line


class Event(TextEnum):
    """What a line is about."""

    MODEL = "model"  # one call of a language model or an embedding model
    TOOL = "tool"  # one call of a tool of this server
    NODE = "node"  # one node of a run, or one tool call of an agent node
    RUN = "run"
    CONVERSATION = "conversation"  # a model that writes workflows, from its task to its report


folder: Path | None = None
# The facts that go into every line written inside a block of during.
context: ContextVar[Mapping[str, Any]] = ContextVar("context", default=MappingProxyType({}))
# The counts of every block of during that we are in.
usages: ContextVar[tuple[Facts, ...]] = ContextVar("usages", default=())


def start(path: str | Path) -> None:
    """Write the log to files in the folder path from now on."""
    global folder
    folder = Path(path).resolve()


def stop() -> None:
    global folder
    folder = None


def write(event: Event, **facts: Any) -> None:
    """Write one line. A failed write never fails the work it describes."""
    if not folder:
        return
    line = {"time": round(time.time(), 3), "event": event, **context.get()}
    line.update({key: shorten(value) for key, value in facts.items()})
    try:
        append(folder / f"{time.strftime('%Y-%m-%d')}.jsonl", line)
    except OSError as problem:
        print(f"the log in {folder} was not written: {problem}", file=sys.stderr)


def shorten(value: Any) -> Any:
    value = plain(value)
    text = value if isinstance(value, str) else json.dumps(value, ensure_ascii=False, default=str)
    return value if len(text) <= longest_value else f"{text[:longest_value]} [cut, {len(text)} characters]"


@contextmanager
def timed(event: Event, **facts: Any) -> Iterator[Facts]:
    """Write a line when the block ends, with its seconds, its error, and what the block adds to the facts."""
    begin = time.perf_counter()
    try:
        yield facts
    except BaseException as problem:
        facts["error"] = str(problem) or type(problem).__name__
        raise
    finally:
        write(event, seconds=round(time.perf_counter() - begin, 3), **facts)


@contextmanager
def during(**facts: Any) -> Iterator[Facts]:
    """Put facts, such as the id of a run, into every line of the block. Gives the count of what its models used."""
    usage = {"model_calls": 0, "tokens_read": 0, "tokens_written": 0}
    inside, counting = context.set({**context.get(), **facts}), usages.set((*usages.get(), usage))
    try:
        yield usage
    finally:
        context.reset(inside)
        usages.reset(counting)


def count(tokens_read: int, tokens_written: int) -> None:
    """Add one model call to every block of during that we are in."""
    for usage in usages.get():
        usage["model_calls"] += 1
        usage["tokens_read"] += tokens_read
        usage["tokens_written"] += tokens_written


def lines(path: str | Path, days: int = 1) -> list[Facts]:
    """The lines of the latest days that have a log."""
    return [line for file in sorted(Path(path).glob("*.jsonl"))[-days:] for line in read(file)]


def summary(found: Iterable[Facts]) -> Facts:
    """What the models used, and how often each tool and workflow was called and failed."""
    models: dict[str, Facts] = {}
    tools: dict[str, Facts] = {}
    runs: dict[str, Facts] = {}
    for line in found:
        if line["event"] == Event.MODEL:
            add(models, line["model"], line, "tokens_read", "tokens_written")
        elif line["event"] == Event.TOOL:
            add(tools, line["tool"], line)
        elif line["event"] == Event.RUN:
            add(runs, line["workflow"], line, "role_calls")
    return {"models": models, "tools": tools, "runs": runs}


def add(table: dict[str, Facts], name: str, line: Facts, *numbers: str) -> None:
    row = table.setdefault(name, {"calls": 0, "errors": 0, "seconds": 0.0, **dict.fromkeys(numbers, 0)})
    row["calls"] += 1
    row["errors"] += bool(line.get("error"))
    row["seconds"] = round(row["seconds"] + (line.get("seconds") or 0), 1)
    for number in numbers:
        row[number] += line.get(number) or 0
