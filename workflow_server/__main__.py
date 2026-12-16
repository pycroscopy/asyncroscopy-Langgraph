import argparse
import json
import os
import signal
import sys
from dataclasses import replace
from pathlib import Path
from types import FrameType
from typing import Any, Sequence

from . import authoring, run_receipts, server
from .agents import Model
from .challenge import Task
from .export import export, mode_folder, score
from .graph import run
from .library import Author, Drafts, Library
from .proving import ChallengeJudge, prove, ship
from .scope import Backend, plain
from .search import Finder
from .servers import Connected
from .settings import Settings, read_settings, server_settings
from .walk_workflow import RunStatus, TraceEntry


def key_values(pairs: list[str]) -> dict[str, Any]:
    given = {}
    for pair in pairs:
        key, equals, value = pair.partition("=")
        if not equals:
            raise ValueError(f"--input needs key=value, not {pair!r}")
        try:
            given[key] = json.loads(value)
        except json.JSONDecodeError:
            given[key] = value
    return given


def show(value: Any) -> None:
    print(json.dumps(value, indent=2, ensure_ascii=False))


def chosen(args: argparse.Namespace) -> Settings:
    settings = read_settings(args.config) if args.config else Settings()
    if getattr(args, "backend", ""):
        key = "autoscript" if args.backend == Backend.DIRECT else "url"
        settings = replace(
            settings,
            servers=(server_settings("microscope", {key: args.address}),),
            microscope="microscope",
            app="",
        )
    if getattr(args, "model", ""):
        settings = replace(settings, agent=replace(settings.agent, model=args.model))
    return settings


def run_workflow(library: Library, args: argparse.Namespace, settings: Settings) -> int:
    workflow = library.workflow(args.name)
    given = workflow.check().check_inputs(key_values(args.input))
    scope = Connected(settings, library)
    if scope.problem:
        print(scope.problem, file=sys.stderr)

    def stop(*_: int | FrameType | None) -> None:
        print("stopping before the next microscope call", file=sys.stderr)
        scope.stop_flag.set()

    def follow(entry: TraceEntry) -> None:
        print(
            f"{entry['node']} {entry['visit']}  {entry['seconds']} s  {entry.get('error', '')}".rstrip(),
            file=sys.stderr,
        )

    before = signal.signal(signal.SIGINT, stop)
    try:
        record = run(
            workflow,
            scope,
            given,
            on_event=None if args.json else follow,
            model=Model(settings.agent) if settings.agent.model else None,
        )
    finally:
        signal.signal(signal.SIGINT, before)
        scope.close()
    library.save_run(record)
    authoring.learn(library, record)
    if args.json:
        show(plain(record, None))
    else:
        print(f"{record['workflow']} {record['status']} in {record['seconds']} s, run {record['run_id']}")
        show(plain(record["outputs"]))
        if record["error"]:
            print(record["error"], file=sys.stderr)
    return 0 if record["status"] == RunStatus.DONE else 1


def write_receipt(library: Library, args: argparse.Namespace) -> int:
    if not args.challenges:
        print(
            "receipt needs --challenges or MLM3_CHALLENGES: the folder of the MLM3_Challenges repository",
            file=sys.stderr,
        )
        return 2
    workflow = args.workflow or str(args.task)
    scored = score(Task(args.task), library, workflow, args.challenges, args.port, args.seeds)
    if "runs" not in scored:
        print("\n".join(scored.get("problems") or ["the scorer returned no runs"]), file=sys.stderr)
        return 1
    folder = run_receipts.write(
        args.dir,
        args.task,
        scored,
        scored["file"],
        workflow,
        scored["export_hash"],
        args.seeds,
        args.challenges,
        f"127.0.0.1:{args.port}",
    )
    problems = run_receipts.verify(folder)
    print((folder / "README.md").read_text(encoding="utf-8"))
    print("\n".join(problems) or f"{folder} checks out")
    return 1 if problems else 0


def prove_workflow(workbench: Drafts, args: argparse.Namespace) -> int:
    if not args.challenges:
        print(
            "prove needs --challenges or MLM3_CHALLENGES: the folder of the MLM3_Challenges repository",
            file=sys.stderr,
        )
        return 2
    name = args.workflow or str(args.task)
    if args.file:
        file = Path(args.file)
        guide = file.with_suffix(".md")
        spec = json.loads(file.read_text(encoding="utf-8"))
        name = spec["name"]
        if workbench.latest(name):
            workbench.delete(
                name
            )  # the file replaces it in these drafts; the library keeps its own until a proof admits the file
        workbench.create(spec, guide.read_text(encoding="utf-8") if guide.exists() else "", Author.PERSON)
    outcome = prove(
        Task(args.task), workbench, name, ChallengeJudge(Path(args.challenges), args.port, tuple(args.seeds))
    )
    print(f"{name}: {outcome.verdict.summary()}")
    for error in outcome.verdict.errors():
        print(f"  error: {error}")
    if outcome.verdict.proven and not outcome.refused:
        print(
            f"proven; the library now has new versions of: {', '.join(outcome.admitted) or 'nothing, it had them'}"
        )
    if outcome.refused:
        print(f"not admitted: {outcome.refused}")
    if outcome.demoted:
        print(f"no longer proven, so the library stopped serving: {', '.join(outcome.demoted)}")
    if args.ship and outcome.verdict.proven and not outcome.refused:
        print(
            "proof written to proofs.json"
            if ship(Task(args.task), workbench, name, outcome)
            else "not shipped: it differs from the workflows in the repository"
        )
    return 0 if outcome.verdict.proven and not outcome.refused else 1


def parse(argv: Sequence[str] | None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        prog="workflow_server", description="Microscope workflows that run without a language model."
    )
    parser.add_argument(
        "--config", help="YAML file that names the servers, the agent model and the library file"
    )
    parser.add_argument(
        "--db", help="library file; the default is WORKFLOW_SERVER_DB or ~/.workflow_server/workflows.db"
    )
    commands = parser.add_subparsers(dest="command", required=True)
    commands.add_parser("list", help="list the proven workflows and agents in the library")
    finding = commands.add_parser(
        "find",
        help="search workflows, agents, roles, steps and the tools of servers that were connected before",
    )
    finding.add_argument("query", nargs="*")
    finding.add_argument("--kind", default="", choices=["", *authoring.FoundKind])
    viewing = commands.add_parser("view", help="show one workflow")
    viewing.add_argument("name")
    viewing.add_argument(
        "--part", default="", help="guide, spec, mermaid, lessons, runs, versions or a node name"
    )
    running = commands.add_parser(
        "run", help="run one workflow, proven or shipped; the exit code is 0 only when it finishes"
    )
    running.add_argument("name")
    running.add_argument(
        "--input", action="append", default=[], metavar="KEY=VALUE", help="one input, with the value in JSON"
    )
    running.add_argument("--json", action="store_true", help="print the whole record")
    proving = commands.add_parser(
        "prove",
        help="score a workflow on a task with the organisers' scorer; a clean pass on every seed admits it to the library",
    )
    proving.add_argument("task", choices=list(Task))
    proving.add_argument(
        "--workflow", default="", help="a workflow that is proven or shipped; the default is the task's own"
    )
    proving.add_argument(
        "--file",
        default="",
        help="a workflow in a JSON file, with the guide from a .md file of the same name",
    )
    proving.add_argument(
        "--ship",
        action="store_true",
        help="write the proof into proofs.json, for a shipped workflow that passed",
    )
    serving = commands.add_parser("serve", help="start the MCP server for agents", description=server.policy)
    for command in (running, serving):
        command.add_argument(
            "--backend",
            choices=list(Backend),
            default="",
            help="use one server in place of the ones in the config",
        )
        command.add_argument("--address", default="", help="HOST:PORT for direct, a URL for mcp")
        command.add_argument("--model", default="", help="the model for agent nodes")
    serving.add_argument("--port", type=port_number, default=0)
    exporting = commands.add_parser(
        "export", help="write standalone skill files for challenge 3.13, one per task"
    )
    exporting.add_argument("dir", nargs="?", default="skills")
    exporting.add_argument(
        "--task",
        action="append",
        choices=list(Task),
        help=f"only these tasks; the default is all {len(Task)}",
    )
    receipting = commands.add_parser(
        "receipt",
        help="score one task's exported skill with the organisers' scorer and write a checked receipt",
    )
    receipting.add_argument("task", choices=list(Task))
    receipting.add_argument("dir", help="new folder for the receipt")
    receipting.add_argument(
        "--workflow", default="", help="the workflow to export; the default is the task's own"
    )
    for command in (receipting, proving):
        command.add_argument(
            "--challenges",
            default=os.environ.get("MLM3_CHALLENGES", ""),
            help="the MLM3_Challenges folder, or MLM3_CHALLENGES",
        )
        command.add_argument(
            "--seeds",
            type=int,
            nargs="+",
            default=[1, 2, 3],
            help="development seeds only; 101-105 are refused",
        )
        command.add_argument(
            "--port", type=port_number, default=7524, help="the port of the TEM twin the scorer uses"
        )
    verifying = commands.add_parser(
        "verify-receipt",
        help="check a receipt against its own files; the exit code is 0 only when it checks out",
    )
    verifying.add_argument("dir")
    args = parser.parse_args(argv)
    if bool(getattr(args, "backend", "")) != bool(getattr(args, "address", "")):
        parser.error("--backend and --address go together")
    if args.command == "run" and not (args.backend or args.config):
        parser.error("run needs --config FILE before it, or --backend and --address after it")
    return args


def act(args: argparse.Namespace) -> int:
    if args.command == "verify-receipt":
        problems = run_receipts.verify(args.dir)
        print("\n".join(problems) or f"{args.dir} checks out")
        return 1 if problems else 0
    settings = chosen(args)
    library = Library(args.db or settings.database or None)
    workbench = Drafts(
        library, shipped=True
    )  # the proven workflows and those in the repository, to run, export and prove
    try:
        if args.command == "run":
            return run_workflow(workbench, args, settings)
        if args.command == "prove":
            return prove_workflow(workbench, args)
        if args.command == "export":
            for report in export(args.dir, [Task(task) for task in args.task or Task], workbench):
                print(
                    f"{Path(args.dir) / mode_folder(report.task) / report.task}.py  workflow {report.workflow} {report.workflow_hash[:12]}  file {report.export_hash[:12]}"
                )
            return 0
        if args.command == "receipt":
            return write_receipt(workbench, args)
        if args.command == "serve":
            server.serve(Drafts.beside(library), replace(settings, http_port=args.port or settings.http_port))
            return 0
        if args.command == "list":
            for row in library.all():
                print(
                    f"{row['name']}  {row['spec']['description']}  [{authoring.tests(library, row['name'])}]"
                )
            return 0
        if args.command == "find":
            reply = authoring.find(library, Finder(library, settings.search), " ".join(args.query), args.kind)
        else:
            reply = authoring.view(library, args.name, args.part)
    finally:
        workbench.close()
        library.close()
    show(reply)
    return 0 if reply["ok"] else 1


def port_number(text: str) -> int:
    value = int(text)
    if not 1 <= value <= 65535:
        raise argparse.ArgumentTypeError("a port is a number from 1 to 65535")
    return value


def main(argv: Sequence[str] | None = None) -> int:

    try:
        return act(parse(argv))
    except (KeyError, OSError, RuntimeError, ValueError) as problem:
        print(authoring.say(problem) if isinstance(problem, KeyError) else problem, file=sys.stderr)
        return 1


if __name__ == "__main__":
    sys.exit(main())
