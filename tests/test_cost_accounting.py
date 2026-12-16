"""The factory records what each candidate cost: model calls, tokens, twin time and validation problems, with totals."""

import json
import sys
from argparse import Namespace
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parents[1] / "benchmarks"))
import factory as factory_module  # noqa: E402
from factory import Factory, Status  # noqa: E402

from workflow_server.challenge import Task  # noqa: E402


class Costed(Factory):
    """The real author(), validate() bookkeeping and record(), with a scripted model conversation and scorer."""

    def evaluate(self, task, name, seeds):
        self.twin_seconds = 12.5
        passed = name.endswith("v2")
        return [
            {"seed": seed, "passed": passed, "seconds": 2.5, "result": "{}", "export_hash": f"hash-{name}"}
            for seed in seeds
        ]

    def validate(self, state):
        problems = ["node x: no such role"] if state["attempt"] == 1 else []
        history = [*state["history"][:-1], {**state["history"][-1], "validation_problems": problems}]
        return {"problems": problems, "history": history}


def test_each_attempt_and_the_campaign_record_their_cost(tmp_path, monkeypatch):
    class Talk:
        def __init__(self, options):
            pass

        async def write(self, text):
            return {
                "calls": [{"tool": "draft_workflow"}] * 3,
                "report": "saved",
                "usage": {"model_calls": 4, "tokens_read": 9000, "tokens_written": 700},
            }

    monkeypatch.setattr(factory_module, "make_author", Talk)
    factory = Costed(
        Namespace(
            out=str(tmp_path), requests=str(Path(__file__).parents[1] / "benchmarks" / "requests_tasks.json")
        )
    )
    end = factory.graph().invoke({"task": Task.TEM_AUTOFOCUS}, {"recursion_limit": 80})
    assert end["status"] == Status.HOLDOUT_PASSED and end["attempt"] == 2
    record = json.loads((tmp_path / "tem_autofocus.json").read_text())
    first, second = record["history"]
    assert (
        first["model_calls"] == 4
        and first["tokens_read"] == 9000
        and first["validation_problems"] == ["node x: no such role"]
    )
    assert second["validation_problems"] == [] and second["twin_seconds"] == 12.5
    assert record["totals"] == {
        "candidates": 2,
        "model_calls": 8,
        "tokens_read": 18000,
        "tokens_written": 1400,
        "author_seconds": record["totals"]["author_seconds"],
        "twin_seconds": 25.0,
    }
