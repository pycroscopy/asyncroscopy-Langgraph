import json
import os

import pytest
from test_nodes import Script, looped

from workflow_server.agents import Model
from workflow_server.graph import run
from workflow_server.save_training_data import TrainingLog
from workflow_server.settings import AgentSettings, from_raw


class Kept(Script):
    """The scripted model, with the real Model.keep for saving finished conversations."""

    def __init__(self, path, *turns):
        super().__init__(*turns)
        self.log = TrainingLog(path)

    keep = Model.keep


def test_a_finished_conversation_is_one_line_with_its_outcome(library, scope, tmp_path):
    file = tmp_path / "turns.jsonl"
    script = Kept(
        file, [("read_optics_focus", {}), ("read_optics_focus", {})], [("answer", {"good_enough": True})]
    )
    assert run(looped(library), scope, model=script)["status"] == "done"
    (line,) = TrainingLog(file).lines()
    roles = [m["role"] for m in line["messages"]]
    assert roles == ["system", "user", "assistant", "tool", "tool", "assistant"], (
        roles
    )  # both tool replies follow their call
    assert line["outcome"] == {
        "agent": "focus_judge",
        "status": "answered",
        "answer": {"good_enough": True, "why": ""},
    }
    assert line["messages"][1]["content"][1]["image_url"]["url"].startswith("data:image/png;base64,")
    assert line["messages"][2]["tool_calls"][0]["function"] == {
        "name": "read_optics_focus",
        "arguments": "{}",
    }
    assert line["messages"][3]["tool_call_id"] == "0" and line["tools"][0]["type"] == "function"


def test_two_runs_with_one_prompt_get_two_ids_and_a_label_grades_one(library, scope, tmp_path):
    file = tmp_path / "turns.jsonl"
    workflow = looped(library)
    for _ in range(2):
        run(workflow, scope, model=Kept(file, [("answer", {"good_enough": True})]))
    first, second = TrainingLog(file).lines()
    assert first["conversation"] != second["conversation"]
    TrainingLog(file).label(first["conversation"], {"score": 0.96})
    graded = {line["conversation"]: line["outcome"].get("score") for line in TrainingLog(file).lines()}
    assert graded == {first["conversation"]: 0.96, second["conversation"]: None}
    target = tmp_path / "fine_tune.jsonl"
    assert TrainingLog(file).export(target, keep=lambda outcome: outcome.get("score", 0) > 0.9) == 1
    (strict,) = [json.loads(text) for text in target.read_text(encoding="utf-8").splitlines()]
    assert set(strict) == {"messages", "tools"}


def test_a_failed_write_never_fails_the_run(library, scope, tmp_path):
    blocked = tmp_path / "taken"
    blocked.write_text("a file, so no folder can be made here")
    script = Kept(blocked / "turns.jsonl", [("answer", {"good_enough": True})])
    assert run(looped(library), scope, model=script)["status"] == "done"


def test_lines_are_whole_when_many_threads_write(tmp_path):
    import threading

    file = tmp_path / "turns.jsonl"
    big = [{"role": "user", "content": "x" * 50000}]
    threads = [
        threading.Thread(
            target=lambda: [TrainingLog(file).save("m", big, [], {"status": "answered"}) for _ in range(5)]
        )
        for _ in range(4)
    ]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join()
    assert len(TrainingLog(file).lines()) == 20 and os.path.getsize(file) > 1_000_000


def test_nothing_is_saved_without_a_file():
    assert Model(AgentSettings(model="m")).keep("m", [], [], {}) == ""


def test_the_config_takes_a_training_data_file():
    settings = from_raw({"agent": {"model": "m", "training_data": "outputs/training/turns.jsonl"}})
    assert settings.agent.training_data == "outputs/training/turns.jsonl"
    with pytest.raises(ValueError, match="training_data must be text"):
        from_raw({"agent": {"training_data": 5}})
