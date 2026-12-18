"""Export the five frozen EDMORE graphs offline with python -m valency.reproduce."""

import argparse
import json
from pathlib import Path

from workflow_server import Drafts, Library
from workflow_server.export.challenge import Task
from workflow_server.export.export import assemble

ROOT = Path(__file__).resolve().parents[1]
GRAPHS = Path(__file__).with_name("workflows")
OUTPUT = ROOT / "outputs" / "valency"


def export_graphs(graphs, target):
    target.mkdir(parents=True, exist_ok=False)
    for task in Task:
        graph = json.loads((graphs / f"{task.value}.json").read_text(encoding="utf-8"))
        home = Library(":memory:", seed=False)
        book = Drafts(home)
        try:
            book.create(graph)
            source, _ = assemble(task, book, graph["name"])
            path = target / f"{task.value}.py"
            path.write_text(source, encoding="utf-8", newline="\n")
            print(path)
        finally:
            book.close()
            home.close()


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--graphs", type=Path, default=GRAPHS)
    parser.add_argument("--out", type=Path, default=OUTPUT / "rebuilt", help="New directory")
    args = parser.parse_args()
    export_graphs(args.graphs, args.out)
