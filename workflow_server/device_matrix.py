"""Which workflows each microscope can run, in one table across configs: the proof that one library drives them all.

A config names one microscope and its servers. survey connects to it, asks why_not for every workflow, and reads the
latest run of each workflow on that bench from the config's own library. A run counts as the same workflow only when its
hash is the hash of the workflow now. table turns the surveys into Markdown, made only from the surveys.
"""

from dataclasses import asdict, dataclass, field
from pathlib import Path
from typing import Any

from .graph import why_not
from .library import Drafts, Library
from .servers import Connected
from .settings import read_settings


@dataclass
class Survey:
    """One microscope, as one config reaches it."""

    config: str
    bench: str = ""
    backend: str = "none"
    problem: str = ""
    roles: list[str] = field(default_factory=list)
    missing: dict[str, str] = field(default_factory=dict)  # role -> why this microscope lacks it
    workflows: dict[str, dict[str, Any]] = field(default_factory=dict)  # name -> roles, why_not, latest run


def survey(config: str | Path) -> Survey:
    settings = read_settings(config)
    library = Library(settings.database or None)
    drafts = Drafts(library, shipped=True)
    scope = Connected(settings, library)
    try:
        found = Survey(str(config), scope.bench, str(scope.kind), scope.problem, sorted(scope.available()))
        if scope.microscope:
            found.missing = dict(sorted(getattr(scope.microscope.scope, "missing", {}).items()))
        latest: dict[str, dict[str, Any]] = {}
        for run in library.runs(limit=1000):  # newest first
            if run["bench"] == found.bench:
                latest.setdefault(run["workflow"], run)
        for row in drafts.all():
            workflow = drafts.workflow(row["name"])
            run = latest.get(row["name"])
            found.workflows[row["name"]] = {
                "roles": sorted(workflow.roles()),
                "why_not": why_not(workflow, scope, settings.agent.model)
                if scope.microscope
                else found.problem,
                "hash": workflow.hash(),
                "run": run
                and {
                    "status": str(run["status"]),
                    "seconds": run["seconds"],
                    "same_workflow": run["hash"] == workflow.hash(),
                    "run_id": run["run_id"],
                },
            }
        return found
    finally:
        scope.close()
        drafts.close()
        library.close()


def cell(one: dict[str, Any]) -> str:
    sign = "no" if one["why_not"] else "yes"
    run = one["run"]
    if not run:
        return sign
    seconds = f" {run['seconds']:.0f} s" if run["seconds"] is not None else ""
    older = "" if run["same_workflow"] else ", older version"
    return f"{sign}; last run {run['status']}{seconds}{older}"


def table(surveys: list[Survey]) -> str:
    names = sorted({name for one in surveys for name in one.workflows})
    heads = [one.bench or Path(one.config).stem for one in surveys]
    lines = [
        "# Workflows by microscope",
        "",
        "Each column is one config. `yes` means this microscope has every role the workflow needs. The hash is the",
        "workflow's own; a run of another version is marked older.",
        "",
        "| workflow | hash | " + " | ".join(heads) + " |",
        "|---" * (len(heads) + 2) + "|",
    ]
    for name in names:
        cells = [cell(one.workflows[name]) if name in one.workflows else "not in library" for one in surveys]
        hashes = {one.workflows[name]["hash"][:10] for one in surveys if name in one.workflows}
        shown = hashes.pop() if len(hashes) == 1 else "differs"
        lines.append(f"| {name} | `{shown}` | " + " | ".join(cells) + " |")
    for head, one in zip(heads, surveys):
        lines += ["", f"## {head}", "", f"Config `{one.config}`, backend {one.backend}."]
        if one.problem:
            lines.append(f"Problem: {one.problem}")
        lines.append(f"Roles ({len(one.roles)}): {', '.join(one.roles) or 'none'}")
        lines += [f"- missing {role}: {why}" for role, why in one.missing.items()]
        blocked = {name: w["why_not"] for name, w in one.workflows.items() if w["why_not"]}
        lines += [f"- {name}: {why}" for name, why in sorted(blocked.items())]
    return "\n".join(lines) + "\n"


def as_json(surveys: list[Survey]) -> list[dict[str, Any]]:
    return [asdict(one) for one in surveys]
