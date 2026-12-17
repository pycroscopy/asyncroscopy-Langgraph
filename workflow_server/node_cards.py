"""The cards that find_nodes shows: one for each workflow, agent, role, step and tool, with its inputs and outputs."""

import json
from typing import Any

from .graph import entry, is_agent
from .library import Author, Library, Row
from .roles import Role, Rule, Rules, TextEnum, ValueType, roles
from .search import Item
from .steps import steps
from .tools import Card, tool_inputs

Reply = dict[str, Any]
# the roles, tools, model and fixed scan size that are connected now, or None when nobody has looked
Here = dict[str, Any] | None


class FoundKind(TextEnum):
    WORKFLOW = "workflow"
    AGENT = "agent"
    ROLE = "role"
    STEP = "step"
    TOOL = "tool"


def say(problem: BaseException) -> str:
    return str(problem.args[0]) if problem.args else type(problem).__name__


def describe(rule: Rule) -> str:
    """A rule in one line: type, unit, range, default and what it is for."""
    text = " ".join(part for part in (rule.get("type", ValueType.ANY), rule.get("unit", "")) if part)
    if rule.get("min") is not None or rule.get("max") is not None:
        text += f", {rule.get('min', '')} to {rule.get('max', '')}"
    if rule.get("choices"):
        text += f", one of {', '.join(map(str, rule['choices']))}"
    if "default" in rule:
        text += ", optional" if rule["default"] in (None, "") else f", default {rule['default']}"
    return text + (f": {rule['doc']}" if rule.get("doc") else "")


def ports(rules: Rules) -> dict[str, str]:
    return {name: describe(rule) for name, rule in rules.items()}


def role_card(role: Role) -> Reply:
    card = {"role": role.name, "does": role.doc}
    if role.can_act:
        card.update(act_with=ports(role.sets), act_gives=ports(role.outputs(False)))
    if role.can_read:
        card["read_gives"] = ports(role.outputs(True))
    return card


def step_card(name: str) -> Reply:
    return {
        "step": name,
        "does": steps[name].doc,
        "with": ports(steps[name].inputs),
        "gives": ports(steps[name].outputs),
    }


port_fields = ("with", "gives", "act_with", "act_gives", "read_gives")


def names_only(card: Reply) -> Reply:
    """The card with only the names of what it takes and gives: units and docs come when the author asks by exact name."""
    return {
        key: list(value) if key in port_fields and isinstance(value, dict) else value
        for key, value in card.items()
    }


def tool_card(card: Card, connected: set[str] | None) -> Reply:
    shown = {
        "tool": card["name"],
        "does": card["description"][:600],
        "with": ports(tool_inputs(card)),
        "gives": {"value": "what the tool returns", "images": "the pictures it returns, drawn for the eye"},
    }
    if card["role"]:
        shown["role"] = card["role"]
    if connected is not None and card["name"] not in connected:
        shown["can_run"] = False
        shown["note"] = f"the server {card['server']} is not connected now"
    return shown


def tests(library: Library, name: str) -> str:
    """How the runs of the newest version went, in one line."""
    record = library.record(name)
    if not record["runs"]:
        return "this version has not run yet"
    took = f", about {record['mean_seconds']} s" if record["mean_seconds"] is not None else ""
    return (
        "; ".join(
            f"{one['finished']} of {one['runs']} runs finished on {bench}"
            + (f", {one['checked']} checked by a person" if one["checked"] else "")
            for bench, one in sorted(record["benches"].items())
        )
        + took
    )


def proven(library: Library, name: str) -> str:
    """How a workflow was proven, or that it is a draft that no judge has passed."""
    proof = library.proof(name)
    if not proof:
        return "no: a draft, not yet passed cleanly on every seed of a task"
    return (
        f"as the skill for {proof['task']}: {proof['found']}"
        if proof["via"] == name
        else f"inside {proof['via']}, proven for {proof['task']}"
    )


endings = ("answered", "failed", "gave_up", "stopped")  # how an agent run ends, as converse records it


def history(found: dict[str, Any]) -> str:
    """The timeline of a .md skill in one line: how its latest runs ended, and the last failure."""
    ended = [
        (next((part for part in line[2:].split(" | ") if part in endings), ""), line)
        for line in found["timeline"]
    ]
    if not ended:
        return "no runs yet"
    answered = sum(status == "answered" for status, _ in ended)
    text = f"answered {answered} of the latest {len(ended)} runs ({found['runs']} in all)"
    failed = [line for status, line in ended if status not in ("answered", "")]
    return text + (f"; last failure: {failed[-1][2:300]}" if failed else "")


def needed_servers(needs: set[str], outside: set[str]) -> list[str]:
    """The servers a workflow needs connected: "microscope" for its roles, and the server of each tool node."""
    return sorted({tool.split(".", 1)[0] for tool in outside} | ({"microscope"} if needs else set()))


def tested(library: Library, name: str) -> str:
    """In one line: how this version was proven, and how its runs went on each twin or microscope."""
    proof = proven(library, name) if library.proof(name) else ""
    ran = tests(library, name)
    if not proof:
        return f"a draft: {ran}"
    return proof if ran.startswith("this version has not run") else f"{proof}; {ran}"


def entry_card(library: Library, row: Row, here: Here) -> Reply:
    """The short card of a workflow or agent that find_nodes gives: what it does, the names it takes and gives,
    whether it can run here and how it was tested. view_workflow gives the units, defaults and nodes."""
    spec = row["spec"]
    card = {
        "name": row["name"],
        "summary": spec["description"],
        "inputs": list(spec.get("inputs") or {}),
        "outputs": spec.get("answer") or list(spec.get("outputs") or {}),
        "can_run": None,
    }
    if row["author"] != Author.SHIPPED:
        card["written_by"] = row["author"]
    try:
        one = entry(spec, library)
        needs, outside, agents = one.roles(), one.outside(), one.agents()
        card["tested"] = tested(library, row["name"])
    except (KeyError, ValueError) as problem:
        card.update(can_run=False, tested=say(problem))
        return card
    card["servers"] = needed_servers(needs, outside)
    if agents:
        card["agents"] = agents
    if here:
        card.update(can_run_here(needs, outside, agents, here))
    found = library.history(row["name"])
    if found:
        card["history"] = history(found)
    return card


def can_run_here(needs: set[str], outside: set[str], agents: list[str], here: dict[str, Any]) -> Reply:
    """Whether the connected servers have what a workflow needs, and what is missing."""
    missing = sorted(needs - set(here["roles"])) + sorted(outside - set(here["tools"]))
    found = {"can_run": not missing and (not agents or here["model"])}
    if missing:
        found["missing_roles"] = missing
    if agents and not here["model"]:
        found["missing_model"] = "no agent model is set in the config"
    if "acquire.scan" in needs and here.get("scan_size"):
        size = here["scan_size"]
        found["scans_at"] = f"{size} x {size} px on this microscope, whatever size is given"
    return found


def show_item(library: Library, item: Item, here: Here) -> Reply:
    if item["kind"] in (FoundKind.WORKFLOW, FoundKind.AGENT):
        return entry_card(library, item["row"], here)
    if item["kind"] == FoundKind.ROLE:
        return {
            **role_card(roles[item["name"]]),
            **({"can_run": item["name"] in here["roles"]} if here else {}),
        }
    if item["kind"] == FoundKind.STEP:
        return step_card(item["name"])
    return tool_card(item["card"], here["tools"] if here else None)


def items(library: Library) -> list[Item]:
    """Everything that find_nodes searches. about and body are the text that is searched."""
    return [
        *(workflow_item(row, library.history(row["name"])) for row in library.all()),
        *(port_item(FoundKind.ROLE, name, role.doc, role.sets, role.gives) for name, role in roles.items()),
        *(
            port_item(FoundKind.STEP, name, step.doc, step.inputs, step.outputs)
            for name, step in steps.items()
        ),
        *(tool_item(name, card) for name, card in library.tools().items()),
    ]


def workflow_item(row: Row, found: dict[str, Any] | None = None) -> Item:
    """A workflow or agent to search. A .md skill is also found by the words of its latest runs."""
    spec, agent = row["spec"], is_agent(row["spec"])
    body = spec.get("skill", "") + "\n" + row["guide"] if agent else row["guide"]
    if found:
        body += "\n" + "\n".join(found["timeline"])
    return {
        "kind": FoundKind.AGENT if agent else FoundKind.WORKFLOW,
        "name": row["name"],
        "about": spec["description"],
        "body": body,
        "row": row,
    }


def port_item(kind: FoundKind, name: str, doc: str, takes: Rules, gives: Rules) -> Item:
    return {"kind": kind, "name": name, "about": doc, "body": json.dumps({**ports(takes), **ports(gives)})}


def tool_item(name: str, card: Card) -> Item:
    return {
        "kind": FoundKind.TOOL,
        "name": name,
        "about": card["description"][:1500],
        "body": f"{card['role']} {' '.join(card['inputs'].get('properties') or {})}",
        "card": card,
    }
