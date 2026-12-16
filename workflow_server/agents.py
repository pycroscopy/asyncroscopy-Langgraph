import base64
import io
import json
import os
import re
import sys
from concurrent.futures import ThreadPoolExecutor
from typing import TYPE_CHECKING, Any, Callable

import httpx2
import numpy as np
from imageio.v3 import imwrite
from skimage.transform import resize

from .expressions import Names
from .roles import Rule, Rules, ScopeError, Stopped, ValueType, check_args, roles
from .save_training_data import TrainingLog, openai_messages
from .scope import plain
from .settings import AgentSettings
from .tools import tool_inputs

if TYPE_CHECKING:
    from .graph import Agent, Job

rules = (
    "You do one task inside a running microscope workflow. Follow the skill below. Use only the tools you are given, and use them for every fact. "
    "Never invent a value. When the task is done, call the tool answer with the result. If you cannot do the task, call the tool give_up with the reason."
)
widest = 896
longest_reply = 8000
Message = dict[str, Any]
Call = dict[str, Any]
Offer = tuple[str, Rules, Callable[[Names], Names]]


class GaveUp(ScopeError):
    pass


def arguments(call: Call) -> dict[str, Any]:
    args = call["args"]
    try:
        return json.loads(args or "{}") if isinstance(args, str) else args or {}
    except json.JSONDecodeError as problem:
        raise ValueError(f"the arguments are not JSON: {problem}") from None


def picture(image: np.ndarray) -> str:
    image = np.asarray(image, dtype=float)
    low, high = np.nanpercentile(image, [0.5, 99.5])
    shown = np.clip((np.nan_to_num(image, nan=low) - low) / ((high - low) or 1.0), 0, 1)
    if max(shown.shape[:2]) > widest:
        scale = widest / max(shown.shape[:2])
        shown = resize(
            shown,
            (round(shown.shape[0] * scale), round(shown.shape[1] * scale), *shown.shape[2:]),
            anti_aliasing=True,
        )
    file = io.BytesIO()
    imwrite(file, (shown * 255).astype(np.uint8), extension=".png")
    return base64.b64encode(file.getvalue()).decode()


def schema(rule: Rule) -> dict[str, Any]:
    kind = rule.get("type")
    made = (
        {"type": {ValueType.LIST: "array"}.get(kind, kind)}
        if kind not in (None, ValueType.ANY, ValueType.IMAGE)
        else {}
    )
    about = " ".join(
        part for part in (rule.get("doc", ""), f"In {rule['unit']}." if rule.get("unit") else "") if part
    )
    for ours, theirs in (("min", "minimum"), ("max", "maximum"), ("choices", "enum")):
        if rule.get(ours) is not None:
            made[theirs] = rule[ours]
    return {**made, **({"description": about} if about else {})}


def function(name: str, doc: str, takes: Rules) -> dict[str, Any]:
    needed = [key for key, rule in takes.items() if "default" not in rule]
    return {
        "type": "function",
        "function": {
            "name": name,
            "description": doc,
            "parameters": {
                "type": "object",
                "properties": {key: schema(rule) for key, rule in takes.items()},
                "required": needed,
            },
        },
    }


class Model:
    def __init__(self, settings: AgentSettings) -> None:
        self.settings, self.secret = (
            settings,
            os.environ.get(settings.key_env, "") if settings.key_env else "",
        )
        self.native = not settings.url.rstrip("/").endswith("/v1")
        self.worker = ThreadPoolExecutor(1, "model")
        self.log = TrainingLog(settings.training_data) if settings.training_data else None

    def name(self, agent: "Agent") -> str:
        return agent.spec.get("model") or self.settings.model

    def ask(
        self, name: str, messages: list[Message], tools: list[dict[str, Any]], job: "Job"
    ) -> tuple[str, list[Call]]:
        limit = min(self.settings.timeout_s, job.left())
        future = self.worker.submit(self.chat, name, messages, tools, limit)
        while True:
            try:
                return future.result(0.2)
            except TimeoutError:
                if future.done():
                    raise ScopeError(f"the model {name} gave no answer in time") from None
                if job.scope.stop_flag.is_set():
                    raise Stopped("the run was stopped while the model was thinking") from None
            except httpx2.HTTPError as problem:
                raise ScopeError(
                    f"the model {name} at {self.settings.url} did not answer: {str(problem) or type(problem).__name__}"
                ) from problem

    def chat(
        self, name: str, messages: list[Message], tools: list[dict[str, Any]], limit: float
    ) -> tuple[str, list[Call]]:
        """One turn: the model's text and its tool calls, from Ollama's own API or from an OpenAI-compatible /v1 API."""
        return (self._native if self.native else self._open)(name, messages, tools, limit)

    def keep(
        self, name: str, messages: list[Message], tools: list[dict[str, Any]], outcome: dict[str, Any]
    ) -> str:
        """Save a finished conversation as training data when training_data is set. A failed write never fails the run."""
        if not self.log:
            return ""
        try:
            return self.log.save(name, messages, tools, outcome)
        except Exception as problem:
            print(f"training data not saved to {self.log.path}: {problem}", file=sys.stderr)
            return ""

    def _post(self, path: str, body: dict[str, Any], limit: float) -> dict[str, Any]:
        headers = {"Authorization": f"Bearer {self.secret}"} if self.secret else {}
        got = httpx2.post(self.settings.url.rstrip("/") + path, json=body, headers=headers, timeout=limit)
        if got.status_code != 200:
            raise ScopeError(f"the model {body['model']} refused: {got.status_code} {got.text[:300]}")
        return got.json()

    def _native(
        self, name: str, messages: list[Message], tools: list[dict[str, Any]], limit: float
    ) -> tuple[str, list[Call]]:
        sent = []
        for m in messages:
            one = {"role": m["role"], "content": m["content"]}
            if m.get("images"):
                one["images"] = m["images"]
            if m.get("calls"):
                one["tool_calls"] = [
                    {"function": {"name": c["name"], "arguments": c["args"]}} for c in m["calls"]
                ]
            if m.get("tool"):
                one["tool_name"] = m["tool"]
            sent.append(one)
        got = self._post(
            "/api/chat",
            {
                "model": name,
                "messages": sent,
                "tools": tools,
                "stream": False,
                "think": False,
                "keep_alive": "30m",
                "options": {"num_ctx": self.settings.context, "temperature": 0, "seed": 1},
            },
            limit,
        )["message"]
        return got.get("content") or "", [
            {"id": f"call_{i}", "name": c["function"]["name"], "args": c["function"]["arguments"]}
            for i, c in enumerate(got.get("tool_calls") or [])
        ]

    def _open(
        self, name: str, messages: list[Message], tools: list[dict[str, Any]], limit: float
    ) -> tuple[str, list[Call]]:
        sent = openai_messages(messages)
        got = self._post(
            "/chat/completions",
            {"model": name, "messages": sent, "tools": tools, "temperature": 0, "seed": 1},
            limit,
        )["choices"][0]["message"]
        return got.get("content") or "", [
            {"id": c["id"], "name": c["function"]["name"], "args": c["function"]["arguments"]}
            for c in got.get("tool_calls") or []
        ]


def offers(job: "Job", agent: "Agent") -> dict[str, Offer]:
    offered = {}
    for name in agent.tools:
        safe = re.sub(r"[^a-zA-Z0-9_]", "_", name)
        if name in roles:
            role = roles[name]
            if role.can_act:
                offered[f"set_{safe}" if role.can_read else safe] = (
                    role.doc,
                    role.sets,
                    lambda args, name=name: job.scope.act(name, **args),
                )
            if role.can_read and name not in job.scope.unreadable:
                offered[f"read_{safe}"] = (
                    f"Read: {role.doc}",
                    {},
                    lambda args, name=name: job.scope.read(name),
                )
        elif "." in name:
            card = agent.book.tool(name)
            offered[safe] = (
                card["description"][:1000],
                tool_inputs(card),
                lambda args, name=name: job.scope.use(name, args, job.left()),
            )
        else:
            child = agent.child(name)
            offered[safe] = (
                child.spec["description"],
                child.inputs,
                lambda args, child=child, name=name: job.inside(name, child, args),
            )
    return offered


def images_in(value: Any) -> list[np.ndarray]:
    found = value.values() if isinstance(value, dict) else []
    parts = [item for one in found for item in (one if isinstance(one, list) else [one])]
    return [item for item in parts if getattr(item, "ndim", 0) in (2, 3) and min(item.shape[:2]) > 1]


def attempt(job: "Job", agent: "Agent", offered: dict[str, Offer], call: Call, turn: int) -> Names:
    args = arguments(call)
    if call["name"] == "give_up":
        raise GaveUp(str(args.get("reason") or "no reason given"))
    if call["name"] not in offered:
        raise ValueError(
            f"there is no tool {call['name']}; tools: {', '.join([*offered, 'answer', 'give_up'])}"
        )
    _, takes, work = offered[call["name"]]
    label = "/".join([*job.path, call["name"]])
    return job.logged(
        {"node": label, "visit": turn + 1, "given": plain(args)},
        lambda entry: work(check_args(call["name"], args, takes)),
    )


def converse(job: "Job", agent: "Agent", inputs: Names) -> Names:

    offered = offers(job, agent)
    functions = [function(name, doc, takes) for name, (doc, takes, _) in offered.items()]
    functions.append(function("answer", "Give the result and end the task.", agent.answer))
    functions.append(
        function(
            "give_up",
            "End the task without a result.",
            {"reason": {"type": ValueType.STRING, "doc": "what stopped you"}},
        )
    )
    name = job.model.name(agent)
    if not name:
        raise ScopeError(f"the agent {agent.name} has no model; give agent.model in the config")
    messages = [
        {"role": "system", "content": f"{rules}\n\n# Skill: {agent.name}\n\n{agent.spec['skill']}"},
        {
            "role": "user",
            "content": f"{agent.spec['description']}\n\nInputs: {json.dumps(plain(inputs), ensure_ascii=False)}",
            "images": [picture(image) for image in images_in(inputs)],
        },
    ]
    turns = agent.spec.get("max_turns") or job.model.settings.max_turns
    outcome = {"agent": agent.name, "status": "failed"}
    try:
        for turn in range(turns):
            text, calls = job.model.ask(name, messages, functions, job)
            messages.append({"role": "assistant", "content": text, "calls": calls})
            if not calls:
                messages.append(
                    {
                        "role": "user",
                        "content": "Call a tool. Call answer when the task is done, or give_up when it cannot be done.",
                    }
                )
            pictures = []
            for call in calls:
                job.left()
                try:
                    if call["name"] == "answer":
                        answer = check_args("answer", arguments(call), agent.answer)
                        outcome.update(status="answered", answer=plain(answer))
                        return answer
                    got = attempt(job, agent, offered, call, turn)
                    pictures += [(call["name"], image) for image in images_in(got)[:4]]
                    said = json.dumps(plain(got), ensure_ascii=False)
                except (Stopped, GaveUp):
                    raise
                except (ScopeError, ValueError) as problem:
                    said = f"error: {problem}"
                messages.append(
                    {"role": "tool", "tool": call["name"], "id": call["id"], "content": said[:longest_reply]}
                )
            for (
                tool,
                image,
            ) in pictures:  # after every tool reply, so the replies follow the assistant message directly
                messages.append(
                    {"role": "user", "content": f"The picture from {tool}.", "images": [picture(image)]}
                )
        raise ScopeError(f"the agent {agent.name} gave no answer in {turns} turns")
    except (Stopped, GaveUp, ScopeError, ValueError) as problem:
        outcome.update(
            status={Stopped: "stopped", GaveUp: "gave_up"}.get(type(problem), "failed"), error=str(problem)
        )
        raise
    finally:
        keep = getattr(job.model, "keep", None)
        if keep:
            keep(name, messages, functions, outcome)
