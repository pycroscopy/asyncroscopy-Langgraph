"""The model client sends an Anthropic workspace id and version as headers, and only to Anthropic."""

from types import SimpleNamespace

import pytest

from workflow_server import Model, from_raw


@pytest.mark.parametrize(
    "provider,workspace", [("anthropic", "wrkspc_example"), ("anthropic", ""), ("openai", "wrkspc_example")]
)
def test_a_claude_workspace_goes_in_the_headers(monkeypatch, provider, workspace):
    url = f"https://api.{provider}.com/v1"
    settings = from_raw({"agent": {"url": url, "key_env": "TEST_MODEL_KEY", "workspace": workspace}})
    monkeypatch.setenv("TEST_MODEL_KEY", "example")

    def post(endpoint, *, headers, json, timeout):
        assert endpoint == url + "/chat/completions"
        assert headers["Authorization"] == "Bearer example"
        assert "workspace" not in json
        if provider == "anthropic":
            assert headers.get("anthropic-workspace-id") == (workspace or None)
            assert headers["anthropic-version"] == "2023-06-01"
            assert json["max_tokens"] == 8192 and "temperature" not in json and "seed" not in json
        else:
            assert headers == {"Authorization": "Bearer example"}
            assert json["temperature"] == 0 and json["seed"] == 1
        return SimpleNamespace(status_code=200, json=lambda: {"choices": [{"message": {"content": "ok"}}]})

    monkeypatch.setattr("workflow_server.agents.httpx2.post", post)
    assert Model(settings.agent).chat("example", [], [], 10) == ("ok", [])
