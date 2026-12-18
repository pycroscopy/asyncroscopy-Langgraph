"""Draft five new EDMORE graphs using Claude and Bond. Requires API access.
Run python -m valency.benchmark --popup with the local twin running.
Review the saved graphs before passing their directory to valency.evaluate --graphs.
"""

import argparse
import asyncio
import json
import os
from pathlib import Path

from fastmcp import Client
from fastmcp.client.transports import StreamableHttpTransport

from workflow_server import Drafts, Library, Model, from_raw
from workflow_server.export.challenge import Task
from workflow_server.export.export import assemble
from workflow_server.microscopes.call_mcp_server import Headers
from workflow_server.server import make_server

from .__main__ import BOND, Planner, prompt_credentials
from .reproduce import OUTPUT, ROOT


def request_for(prompt):
    # Keep the benchmark's scientific instructions but defer execution to the scorer.
    first, *rest = prompt.split("\n")
    return "\n".join([first.split("Save it")[0], *rest]) + (
        "\nUse the EDMORE AutoScript simulator via the workflow roles. "
        "Submit the graph for independent scoring. No execution here. "
        "Use example inputs for proposal only, preserve all required parameter names. "
        "No other agents, tools or workflow dependencies in the graph."
    )


async def generate(task, prompt, settings, bond):
    home = Library(":memory:", seed=False)
    book = Drafts(home)
    model = Model(settings.agent)
    server = make_server(book, settings, model=model)
    expected = "agent_" + task.value
    plan = {}

    @server.tool()
    def propose_workflow(name: str, inputs: dict, rationale: str) -> dict:
        """Submit one completed graph and example inputs for independent review. Explain literature support."""
        plan.clear()
        try:
            workflow = book.workflow(name).check()
            if name != expected or len(list(workflow.tree())) != 1 or workflow.outside():
                raise ValueError("Use a standalone graph named " + expected)
            assemble(task, book, name)
            plan.update(digest=workflow.hash(), rationale=rationale)
            return {"ready_for_review": True, "next": "Finish with a short report."}
        except Exception as exc:
            return {"problem": str(exc)[:400]}

    try:
        planner = Planner(model, server, bond)
        talk = await planner.write(request_for(prompt))
        calls = talk["calls"]
        if not (plan and planner.search_turn is not None and talk["stopped"] == "answered"
                and calls and calls[-1]["tool"] == "propose_workflow" and calls[-1]["ok"]
                and book.workflow(expected).hash() == plan["digest"]):
            raise RuntimeError(f"No final exportable proposal for {task.value} ({talk['stopped']})")
        print(plan["rationale"])
        return book.workflow(expected).spec
    finally:
        server.runner.close()
        model.worker.shutdown()
        book.close()
        home.close()


async def main(args):
    if args.popup:
        from .popup import popup_credentials

        if not popup_credentials(check=False):
            return
    else:
        prompt_credentials(check=False)
    settings = from_raw({
        "microscope": "twin",
        "servers": {"twin": {"autoscript": f"127.0.0.1:{args.port}"}},
        "agent": {"url": "https://api.anthropic.com/v1", "key_env": "ANTHROPIC_API_KEY",
                  "workspace": os.getenv("ANTHROPIC_WORKSPACE_ID", ""), "model": args.model},
        "search": {"model": ""},
    })
    prompts = json.loads((ROOT / "benchmarks/requests_tasks.json").read_text(encoding="utf-8"))
    args.out.mkdir(parents=True, exist_ok=False)
    remote = StreamableHttpTransport(BOND, auth=Headers(os.environ["VALENCY_TOKEN"]))
    async with Client(remote) as bond:
        for task in Task:
            print("Drafting", task.value, flush=True)
            graph = await generate(task, prompts[task.value], settings, bond)
            path = args.out / f"{task.value}.json"
            path.write_text(json.dumps(graph, indent=2) + "\n", encoding="utf-8")
            print(path)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--popup", action="store_true")
    parser.add_argument("--model", default="claude-sonnet-5-5")
    parser.add_argument("--port", type=int, default=7524)
    parser.add_argument("--out", type=Path, default=OUTPUT / "generated", help="New directory")
    asyncio.run(main(parser.parse_args()))
