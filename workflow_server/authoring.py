"""What the server's tools find_nodes, view_workflow and draft_workflow answer, and the lessons that runs leave.

Each answer is a Reply that a model reads. It has ok, and next says what to do with it. A refusal has problems.
"""

import json
import re
from pathlib import Path
from typing import Any, Iterable

from . import units
from .graph import SKILL, Agent, Entry, entry, is_agent, node_kinds
from .graph_checks import close_to
from .library import Author, Library, Row
from .node_cards import FoundKind, Here, Reply, entry_card, items, proven, say, show_item, tests
from .read_spec import read_spec
from .roles import TextEnum
from .scope import plain
from .search import Finder, Item
from .walk_workflow import RunRecord, RunStatus, Spec
from .walk_workflow import edge_condition as condition
from .walk_workflow import edge_routes as routes

manual_name = "write_a_workflow"
manual = Path(__file__).parent / "guides" / f"{manual_name}.md"
# The places that find_nodes keeps for each kind, so that one kind cannot fill the whole answer.
shares = (((FoundKind.WORKFLOW, FoundKind.AGENT), 3), ((FoundKind.ROLE,), 2), ((FoundKind.STEP,), 2))
parts = ("guide", "spec", "mermaid", "lessons", "runs", "versions")
longest_guide = 6000

after_find = (
    "these are the closest, best first, and not always a fit. Run a workflow with run_workflow; "
    "inputs_from_request on a card are the request's lengths in metres, check them. "
    'To build one, use these as nodes: {"act": role, "with": {...}}, {"read": role}, {"step": name}, '
    '{"tool": name}, {"agent": name} or {"workflow": name}. '
    f"The manual is view_workflow with name {manual_name}"
)
after_save = (
    "saved as a draft. Test it with run_workflow. "
    "If the run fails, patch the workflow and say in reason what was wrong. "
    "It joins the library only when it passes a task's judge without an error on every seed"
)
or_use_similar = ". If one of the similar ones already does this task, delete yours and use that one"


class Action(TextEnum):
    """What draft_workflow does with a spec."""

    CREATE = "create"
    PATCH = "patch"
    DELETE = "delete"
    CHECK = "check"


def fail(problems: str | Iterable[str], next: str) -> Reply:
    return {
        "ok": False,
        "problems": [problems] if isinstance(problems, str) else list(problems),
        "next": next,
    }


# ---- find_nodes ----


def find(
    library: Library,
    finder: Finder,
    query: str = "",
    kind: str = "",
    limit: int = 10,
    here: Here = None,
) -> Reply:
    """Answer find_nodes: everything when query is empty, else the cards that fit it best."""
    kind = str(kind or "").strip().lower().rstrip("s")
    if kind and kind not in list(FoundKind):
        return fail(f"there is no kind {kind!r}", f"use one of {', '.join(FoundKind)}, or leave kind empty")
    everything = [item for item in items(library) if kind in ("", item["kind"])]
    query = str(query or "").strip()
    if not query:
        return list_all(library, everything, here)
    chosen, how = choose(finder, query, everything, limit)
    if not chosen:
        return fail(
            f"nothing matches {query!r}",
            f"search again in other words, or leave the query empty to list all names. Search was {how}",
        )
    reply = {"ok": True, "best": [f"{item['kind']} {item['name']}" for item in chosen], "search": how}
    for word in FoundKind:
        shown = [
            with_request(show_item(library, item, here), item, query)
            for item in chosen
            if item["kind"] == word
        ]
        if shown or word is FoundKind.WORKFLOW:
            reply[f"{word}s"] = shown
    lessons, tries = library.lessons(text=query)[:3], library.trials(text=query)
    if lessons:
        reply["lessons"] = lessons
    if tries:
        reply["failed_tries"] = tries
    return {**reply, "next": after_find}


def list_all(library: Library, everything: list[Item], here: Here) -> Reply:
    """The names of everything, with full cards for the workflows, those that can run now first."""
    cards = [
        entry_card(library, item["row"], here) for item in everything if item["kind"] == FoundKind.WORKFLOW
    ]
    reply = {"ok": True, "workflows": sorted(cards, key=ready_first)}
    for word in (FoundKind.AGENT, FoundKind.ROLE, FoundKind.STEP):
        reply[f"{word}s"] = {item["name"]: item["about"] for item in everything if item["kind"] == word}
    tools: dict[str, list[str]] = {}
    for item in everything:
        if item["kind"] == FoundKind.TOOL:
            tools.setdefault(item["card"]["server"], []).append(item["card"]["tool"])
    return {
        **reply,
        "tools": tools,
        "next": 'call find_nodes with the task, or with exact names such as "optics.focus contrast", '
        "to see inputs and outputs",
    }


def choose(finder: Finder, query: str, everything: list[Item], limit: int) -> tuple[list[Item], str]:
    """The items whose exact names are in the query. If it has other words too, then also the items that fit it best."""
    by_name: dict[str, list[Item]] = {}
    for item in everything:
        by_name.setdefault(item["name"], []).append(item)
    asked = re.split(r"[\s,]+", query)
    named = list(dict.fromkeys(word for word in asked if word in by_name))
    chosen = [item for word in named for item in by_name[word]]
    if named and len(named) >= len(asked):
        return chosen, "by name"
    order, how = finder.rank(query, everything)
    ranked = fitted_first(query, [everything[i] for i in order if everything[i] not in chosen])
    sure = [
        item for kinds, places in shares for item in [one for one in ranked if one["kind"] in kinds][:places]
    ]
    room = max(0, limit - len(chosen) - len(sure))
    others = [item for item in ranked if item not in sure][:room]
    return chosen + [item for item in ranked if item in sure or item in others], how


def ready_first(card: Reply) -> tuple[int, int, str]:
    """Sort key: workflows that can run now first, then by how many servers they need."""
    return ({True: 0, None: 1, False: 2}[card["can_run"]], len(card.get("servers") or ()), card["name"])


def fitted_first(query: str, ranked: list[Item]) -> list[Item]:
    """Of the top three workflows and agents, the first whose length inputs take exactly the lengths in the request goes first."""
    runs = [item for item in ranked if item["kind"] in (FoundKind.WORKFLOW, FoundKind.AGENT)][:3]
    best = next(
        (item for item in runs if units.fit(query, item["row"]["spec"].get("inputs") or {}) is not None), None
    )
    return (
        ranked if best is None or best is runs[0] else [best] + [item for item in ranked if item is not best]
    )


def with_request(card: Reply, item: Item, query: str) -> Reply:
    """A workflow card gets the inputs read from the request, in metres, when they fit it."""
    if item["kind"] not in (FoundKind.WORKFLOW, FoundKind.AGENT) or not query:
        return card
    found = units.fit(query, item["row"]["spec"].get("inputs") or {})
    return {**card, "inputs_from_request": found} if found else card


# ---- view_workflow ----


def view(library: Library, name: str, part: str = "") -> Reply:
    """Answer view_workflow: a summary of one workflow or agent, or one part of it."""
    name, part = str(name or "").strip(), str(part or "").strip()
    if name == manual_name:
        return view_manual(part)
    row = library.latest(name)
    if not row:
        names = [found["name"] for found in library.all()]
        return fail(
            f"there is no workflow {name!r}.{close_to(name, names)}",
            f"workflows: {', '.join(names) or 'none'}. The authoring manual is {manual_name}",
        )
    if not part:
        return summary(library, row)
    found = view_part(library, row, part)
    if found is None:
        known = [*parts, *(row["spec"].get("nodes") or {})]
        return fail(f"{name} has no part {part!r}", f"use one of: {', '.join(known)}")
    return {"ok": True, "name": name, "version": row["version"], **found}


def view_part(library: Library, row: Row, part: str) -> Reply | None:
    name, spec = row["name"], row["spec"]
    if part in (spec.get("nodes") or {}):
        return {"part": part, "node": spec["nodes"][part]}
    if part == "guide":
        return {"guide": row["guide"]}
    if part == "spec":
        return {"spec": spec}
    if part == "lessons":
        return {"lessons": library.lessons(name)}
    if part == "versions":
        return {"versions": library.versions(name)}
    if part == "runs":
        shown = ("run_id", "status", "inputs", "outputs", "error", "seconds", "backend")
        runs = [{**run, "outputs": plain(run["outputs"], 6)} for run in library.runs(name, 5)]
        return {"runs": [{key: run[key] for key in shown} for run in runs]}
    if part == "mermaid" and not is_agent(spec):
        try:
            return {"mermaid": entry(spec, library).mermaid()}
        except (KeyError, ValueError):  # it uses a workflow that is gone
            return None
    return None


def summary(library: Library, row: Row) -> Reply:
    name, spec, guide = row["name"], row["spec"], row["guide"]
    try:
        record, workflow_hash = tests(library, name), entry(spec, library).hash()
    except (KeyError, ValueError) as problem:
        record, workflow_hash = say(problem), row["hash"]
    if len(guide) > longest_guide:
        guide = guide[:longest_guide] + "\n[cut; view part guide for all of it]"
    reply = {
        "ok": True,
        "name": name,
        "version": row["version"],
        "hash": workflow_hash,
        "description": spec["description"],
        "proven": proven(library, name),
        "inputs": spec.get("inputs") or {},
        "guide": guide,
        "tests": record,
    }
    if is_agent(spec):
        shown = ("skill", "tools", "answer", "model", "max_turns")
        reply.update({key: spec[key] for key in shown if spec.get(key)}, kind=FoundKind.AGENT)
    else:
        reply.update(outputs=spec.get("outputs") or {}, graph=drawn(spec), source=outline(spec))
    lessons = library.lessons(name)[:3]
    if lessons:
        reply["lessons"] = lessons
    more = f"start it with run_workflow. For more, give part: {', '.join(parts)} or a node name"
    return {**reply, "next": more}


def outline(spec: Spec) -> str:
    """The nodes in one line each."""
    lines = []
    for name, node in spec["nodes"].items():
        kind = next(kind for kind in node_kinds if kind in node)
        given = f" {json.dumps(node['with'])}" if node.get("with") else ""
        skill = f" skill {node[SKILL]}" if SKILL in node else ""
        lines.append(
            f"{name}: {kind} {node[kind]}{skill}{given}{' (collect)' if node.get('collect') else ''}"
        )
    return "\n".join(lines)


def drawn(spec: Spec) -> dict[str, Any]:
    """The graph as apps draw it."""

    def place(name: str) -> str:
        return {"start": "START", "end": "END"}.get(name, name)

    nodes = {
        name: {
            "block": next(f"{kind} {node[kind]}" for kind in node_kinds if kind in node)
            + (f" skill {node[SKILL]}" if SKILL in node else "")
        }
        for name, node in spec["nodes"].items()
    }
    edges = []
    for edge in routes(spec["edges"]):
        entry = {"from": place(edge["from"]), "to": place(edge["to"])}
        if edge["when"] is not None:
            entry.update(when=condition(edge), otherwise=place(edge["otherwise"]))
        if edge["max_visits"] is not None:
            entry["max_visits"] = edge["max_visits"]
        edges.append(entry)
    return {"nodes": nodes, "edges": edges}


def sections(text: str) -> dict[str, str]:
    """The parts of a Markdown text, by the title of their heading."""
    found = re.split(r"^## (.+)$", text, flags=re.M)
    return dict(zip([title.strip() for title in found[1::2]], [body.strip() for body in found[2::2]]))


def view_manual(part: str) -> Reply:
    text = manual.read_text(encoding="utf-8")
    if part.lower() in ("", "guide", "spec"):
        return {"ok": True, "name": manual_name, "guide": text}
    for title, body in sections(text).items():
        if part.lower() in title.lower():
            return {"ok": True, "name": manual_name, "part": title, "guide": body}
    return fail(f"the manual has no part {part!r}", f"use one of: {', '.join(sections(text))}")


# ---- draft_workflow ----


def manage(
    library: Library,
    action: str,
    name: str = "",
    spec: Any = None,
    guide: str | None = None,
    reason: str = "",
    author: Author = Author.AGENT,
    finder: Finder | None = None,
) -> Reply:
    """Answer draft_workflow: create, patch, delete or check one workflow or agent."""
    action, name = str(action or "").strip().lower(), str(name or "").strip()
    if action not in list(Action):
        return fail(f"there is no action {action!r}", f"use one of: {', '.join(Action)}")
    try:
        spec = read_spec(spec, name)
    except ValueError as problem:
        return fail(say(problem), "nothing was saved. Send spec again as one JSON object")
    name = name or str(spec.get("name", ""))
    if name == manual_name:
        return fail(f"{manual_name} is the manual's name", "choose another name")
    if action == Action.DELETE:
        return remove(library, name)
    exists = library.latest(name)
    refused = refuse(library, action, name, spec, guide, bool(exists))
    if refused:
        return refused
    try:
        workflow = entry(library.merged(name, spec) if exists else {"name": name, **spec}, library)
        bad = workflow.problems() or (library.breaks(workflow) if exists else [])
    except (KeyError, TypeError, ValueError) as problem:
        bad = [say(problem)]
    if bad:
        return fail(bad, how_to_fix(action, bool(exists)))
    notes = draft_notes(library, workflow, None if exists else finder)
    if action == Action.CHECK:
        save = Action.PATCH if exists else Action.CREATE
        more = f"it is valid but not saved. Call draft_workflow with action {save} to save it"
        return {
            "ok": True,
            "name": workflow.name,
            "hash": workflow.hash(),
            "saved": False,
            **notes,
            "next": more,
        }
    if exists and workflow.spec == exists["spec"] and guide in (None, exists["guide"]):
        return fail(
            "the patch changes nothing",
            "send the nodes, edges, inputs, outputs or guide that must be different",
        )
    try:
        if exists:
            made = library.patch(name, spec, guide, author, reason)
        else:
            made = library.create(workflow.spec, guide or "", author, reason)
    except (KeyError, ValueError) as problem:
        return fail(say(problem), "nothing was saved")
    return {
        "ok": True,
        **made,
        **notes,
        "next": after_save + (or_use_similar if notes.get("similar") else ""),
    }


def refuse(library: Library, action: str, name: str, spec: Spec, guide: Any, exists: bool) -> Reply | None:
    """The answer to a request that cannot be done whatever the workflow holds, or None."""
    if action == Action.PATCH and not exists:
        names = [row["name"] for row in library.all()]
        return fail(
            f"there is no workflow {name!r} to patch.{close_to(name, names)}",
            f"use action create for a new workflow. Workflows: {', '.join(names) or 'none'}",
        )
    if action == Action.CREATE and exists:
        return fail(
            f"there is already a workflow named {name}",
            "use action patch to change it, or choose another name",
        )
    if guide is not None and not isinstance(guide, str):
        return fail("guide must be Markdown text", "nothing was saved. Send guide as text")
    if not spec and guide is None:
        return fail(
            "spec is missing",
            f"send the workflow as an object in spec. Call view_workflow with name {manual_name} for the format",
        )
    return None


def how_to_fix(action: str, exists: bool) -> str:
    send = (
        "Send only what changes, but every changed node complete and all edges"
        if exists
        else "Send the whole spec"
    )
    return (
        f"nothing was saved. Fix these and call draft_workflow with action {action} again. {send}. "
        "Call find_nodes with the names for the inputs and outputs of a role, step or tool, "
        f"or view_workflow with name {manual_name} for the format"
    )


def draft_notes(library: Library, workflow: Entry, finder: Finder | None) -> Reply:
    """What the author should see of a valid draft: its graph, the settings it leaves changed, and similar entries."""
    notes = {} if isinstance(workflow, Agent) else {"mermaid": workflow.mermaid()}
    left = sorted(workflow.leaves())
    if left:
        notes["leaves_changed"] = (
            f"{', '.join(left)}. After a run these stay at the last value that the workflow set. "
            "If one must come back to its start, also after an error, "
            f'name it in restore, for example "restore": ["{left[0]}"]'
        )
    if finder:
        kind = FoundKind.AGENT if isinstance(workflow, Agent) else FoundKind.WORKFLOW
        near = [item for item in items(library) if item["kind"] == kind]
        order, _ = finder.rank(workflow.spec["description"], near)
        notes["similar"] = {near[i]["name"]: near[i]["about"] for i in order[:3]}
    return notes


def remove(library: Library, name: str) -> Reply:
    try:
        return {
            "ok": True,
            **library.delete(name),
            "next": "deleted. Its old versions and runs stay in the database",
        }
    except KeyError as problem:
        return fail(say(problem), f"workflows: {', '.join(row['name'] for row in library.all()) or 'none'}")
    except ValueError as problem:
        return fail(say(problem), "first patch or delete the workflows that use it")


# ---- lessons ----


def learn(library: Library, record: RunRecord) -> dict[str, str] | None:
    """Keep a lesson when this run worked and the one before it failed, with the same inputs and another version.

    The lesson is the error of the failed run, and what changed in the workflow since."""
    name = record["workflow"]
    if record["status"] != RunStatus.DONE:
        return None
    before = next((run for run in library.runs(name, 2) if run["run_id"] != record["run_id"]), None)
    if not before or not is_fixed_by(before, record):
        return None
    now, old = library.latest(name), library.spec_of_run(before)
    if not now or not old or library.workflow(name).hash() != record["hash"]:
        return None
    changed = changes_between(old, now["spec"])
    if not changed:
        return None
    what = f"changed {', '.join(changed)}"
    fix = f"{now['request']} ({what})" if now["request"] else what
    library.add_lesson(name, before["error"], fix)
    return {"problem": before["error"], "fix": fix}


def is_fixed_by(failed: Row, record: RunRecord) -> bool:
    """Whether record is a run of another version on the same backend, with the inputs of the run that failed."""
    return (
        failed["status"] == RunStatus.FAILED
        and failed["hash"] != record["hash"]
        and failed["backend"] == record["backend"]
        and all(
            record["inputs"][key] == value
            for key, value in failed["inputs"].items()
            if key in record["inputs"]
        )
    )


def changes_between(old: Spec, new: Spec) -> list[str]:
    """The parts of a spec that differ, such as nodes.shot or edges."""
    changed = []
    for key in sorted(set(old) | set(new)):
        before, after = old.get(key), new.get(key)
        if before == after:
            continue
        if isinstance(before, dict) and isinstance(after, dict):
            changed += [
                f"{key}.{part}"
                for part in sorted(set(before) | set(after))
                if before.get(part) != after.get(part)
            ]
        else:
            changed.append(key)
    return changed
