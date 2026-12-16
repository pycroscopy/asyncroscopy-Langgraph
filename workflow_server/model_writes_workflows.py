"""A model that writes and runs workflows through the workflow server's own MCP tools, the same tools Claude Code or Angstrom use."""

import asyncio
import json
import time
from typing import Any, TypedDict

import httpx2
from fastmcp import Client, FastMCP

from .agents import Message, Model
from .roles import ScopeError

rules = (
    "You work with a microscope workflow library through tools. A workflow is a graph that runs without you. "
    "Use the tools for every fact; never guess a name. When a tool reports problems, fix them and try again. "
    "A run that is done only ran without an error; it has not met the user's goal until its outputs show it. "
    "Before you report, find the success criterion in the request and compare each output with it, in the same unit: "
    "outputs are in metres, radians and seconds, and 1e-6 m is 1 micrometre, 1e-9 m is 1 nanometre. "
    "If an output misses the criterion, the task is not done: fix the workflow and run it again. "
    "Finish with a short plain report of what you made, what the run returned, and whether it meets the criterion, with the numbers."
)
broken = (
    "Your last tool call was not valid JSON, so it never reached the tool. Write it again with less in one call: "
    "create the workflow with its first few nodes and edges, then add the rest with draft_workflow action patch."
)


class ToolCall(TypedDict):
    turn: int
    tool: str
    arguments: dict[str, Any]
    reply: str


class Conversation(TypedDict):
    model: str
    task: str
    seconds: float
    calls: list[ToolCall]
    report: str
    messages: list[Message]
    conversation: str  # its id in the training data, empty when none is kept


def tool_schema(tool: Any, objects_as_text: bool = False) -> dict[str, Any]:
    """The tool for the model. With objects_as_text each object is asked for as JSON text, which the server reads too.

    Ollama's parser for Gemma 4 (0.40.21) damages a correct call that holds more than about 45 strings, and then refuses it.
    A workflow sent as JSON text is one string."""
    parameters = tool.input_schema
    if objects_as_text:
        parameters = {
            **parameters,
            "properties": {
                key: {"type": "string", "description": "one JSON object, written as JSON text"}
                if rule.get("type") == "object"
                else rule
                for key, rule in parameters.get("properties", {}).items()
            },
        }
    return {
        "type": "function",
        "function": {"name": tool.name, "description": tool.description or "", "parameters": parameters},
    }


def reply_text(result: Any) -> str:
    return "\n".join(part.text for part in result.content if getattr(part, "text", None)) or "(empty)"


class Author:
    """Give a model a task in plain words and the server's tools, and let it search, draft, run and repair until it reports.

    server is the workflow server itself (a FastMCP object, in this process) or its address. Override show to log elsewhere."""

    def __init__(
        self,
        model: Model,
        server: FastMCP | str,
        turns: int = 30,
        reply_limit: int = 12000,
        refusals: int = 3,
    ) -> None:
        self.model, self.server, self.turns, self.reply_limit, self.refusals = (
            model,
            server,
            turns,
            reply_limit,
            refusals,
        )

    def show(self, line: str) -> None:
        print(line, flush=True)

    async def write(self, task: str) -> Conversation:
        name, started = self.model.settings.model, time.time()
        messages: list[Message] = [{"role": "system", "content": rules}, {"role": "user", "content": task}]
        calls: list[ToolCall] = []
        refused, report, tools = 0, "", []
        async with Client(self.server) as client:
            tools = [
                tool_schema(tool, getattr(self.model, "native", False)) for tool in await client.list_tools()
            ]
            for turn in range(1, self.turns + 1):
                try:
                    text, asked = await asyncio.to_thread(
                        self.model.chat, name, messages, tools, self.model.settings.timeout_s
                    )
                except ScopeError as problem:
                    refused += 1
                    self.show(f"[{turn}] the model refused: {str(problem)[:300]}")
                    if refused >= self.refusals:
                        break
                    messages.append({"role": "user", "content": broken})
                    continue
                except httpx2.HTTPError as problem:
                    report = (
                        f"the model {name} could not be reached: {str(problem) or type(problem).__name__}"
                    )
                    self.show(f"[{turn}] {report}")
                    break
                messages.append({"role": "assistant", "content": text, "calls": asked})
                if text:
                    report = text
                    self.show(f"[{turn}] {text}")
                if not asked:
                    break
                for call in asked:
                    args: dict[str, Any] = {}
                    try:
                        args = (
                            json.loads(call["args"] or "{}")
                            if isinstance(call["args"], str)
                            else call["args"] or {}
                        )
                        reply = reply_text(await client.call_tool(call["name"], args, raise_on_error=False))
                    except json.JSONDecodeError:
                        reply = broken
                    except Exception as problem:
                        reply = f"the call failed: {problem}"
                    self.show(f"[{turn}] {call['name']} {json.dumps(args)[:300]}\n    -> {reply[:300]}")
                    calls.append({"turn": turn, "tool": call["name"], "arguments": args, "reply": reply})
                    messages.append(
                        {
                            "role": "tool",
                            "tool": call["name"],
                            "id": call["id"],
                            "content": reply[: self.reply_limit],
                        }
                    )
        seconds = round(time.time() - started, 1)
        keep = getattr(self.model, "keep", None)
        outcome = {
            "status": "reported" if report else "no_report",
            "tool_calls": len(calls),
            "seconds": seconds,
        }
        conversation = keep(name, messages, tools, outcome) if keep else ""
        return {
            "model": name,
            "task": task,
            "seconds": seconds,
            "calls": calls,
            "report": report,
            "messages": messages,
            "conversation": conversation,
        }
