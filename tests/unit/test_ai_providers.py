"""The two provider adapters (anora.ai.providers) against a fake HTTP transport, never a real provider: the request
each sends (address, headers, tools, the conversation so far in the provider's own format), the tool calls read
back, a cut-off or refused turn whose calls are not run, the models listed, and an error that never shows the key."""
from __future__ import annotations

import json

import httpx
import pytest

from anora.ai import providers as pv

TOOLS = [{"name": "variables", "description": "the variables", "input_schema": {"type": "object", "properties": {}}}]
TURNS = [{"role": "user", "text": "What is there?"}]


def fake(answers: list, seen: list):
    """A transport answering each request with the next of answers (status, JSON), recording the requests."""
    def handle(req: httpx.Request):
        seen.append(req)
        status, body = answers.pop(0)
        return httpx.Response(status, json=body)
    return httpx.MockTransport(handle)


def make(provider, answers, seen, key="sk-secret-123", url=None):
    cfg = {"provider": provider, "model": "typed-model", "base_url": url or pv.settings.DEFAULT_URL[provider], "key": key}
    return pv.make(cfg, transport=fake(answers, seen))


def test_anthropic_tool_call_and_result():
    seen = []
    reply = {"content": [{"type": "thinking", "thinking": "", "signature": "s"}, {"type": "text", "text": "Let me look."},
                         {"type": "tool_use", "id": "toolu_1", "name": "variables", "input": {}}],
             "stop_reason": "tool_use"}
    p = make("anthropic", [(200, reply), (200, {"content": [{"type": "text", "text": "Five."}], "stop_reason": "end_turn"})], seen)
    r = p.chat("system text", TURNS, TOOLS)
    assert r["text"] == "Let me look." and r["calls"] == [{"id": "toolu_1", "name": "variables", "args": {}}]
    req = seen[0]
    assert str(req.url) == "https://api.anthropic.com/v1/messages"
    assert req.headers["x-api-key"] == "sk-secret-123" and req.headers["anthropic-version"] == pv.ANTHROPIC_VERSION
    body = json.loads(req.content)
    assert body["model"] == "typed-model" and body["system"] == "system text" and body["tools"] == TOOLS
    assert body["messages"] == [{"role": "user", "content": "What is there?"}]
    turns = TURNS + [{"role": "assistant", "text": r["text"], "raw": r["raw"]},
                     {"role": "results", "results": [{"id": "toolu_1", "content": "[1]", "error": False},
                                                     {"id": "toolu_2", "content": "no", "error": True}]}]
    assert p.chat("system text", turns, TOOLS)["text"] == "Five."
    msgs = json.loads(seen[1].content)["messages"]
    assert msgs[1] == {"role": "assistant", "content": reply["content"]}          # thinking blocks sent back unchanged
    assert msgs[2] == {"role": "user", "content": [{"type": "tool_result", "tool_use_id": "toolu_1", "content": "[1]"},
                                                   {"type": "tool_result", "tool_use_id": "toolu_2", "content": "no",
                                                    "is_error": True}]}


def test_openai_tool_call_and_result():
    seen = []
    call = {"id": "call_1", "type": "function", "function": {"name": "variables", "arguments": "{\"unit\": \"d\"}"}}
    msg = {"role": "assistant", "content": None, "tool_calls": [call]}
    p = make("openai", [(200, {"choices": [{"message": msg, "finish_reason": "tool_calls"}]}),
                        (200, {"choices": [{"message": {"role": "assistant", "content": "Done."}, "finish_reason": "stop"}]})],
             seen, url="http://localhost:11434/v1")
    r = p.chat("sys", TURNS, TOOLS)
    assert r["calls"] == [{"id": "call_1", "name": "variables", "args": {"unit": "d"}}] and r["text"] == ""
    req = seen[0]
    assert str(req.url) == "http://localhost:11434/v1/chat/completions"
    assert req.headers["authorization"] == "Bearer sk-secret-123"
    body = json.loads(req.content)
    assert body["messages"] == [{"role": "system", "content": "sys"}, {"role": "user", "content": "What is there?"}]
    assert body["tools"] == [{"type": "function", "function": {"name": "variables", "description": "the variables",
                                                                "parameters": {"type": "object", "properties": {}}}}]
    turns = TURNS + [{"role": "assistant", "text": "", "raw": r["raw"]},
                     {"role": "results", "results": [{"id": "call_1", "content": "[1]", "error": False}]}]
    assert p.chat("sys", turns, TOOLS)["text"] == "Done."
    msgs = json.loads(seen[1].content)["messages"]
    assert msgs[2] == {"role": "assistant", "content": None, "tool_calls": [call]}
    assert msgs[3] == {"role": "tool", "tool_call_id": "call_1", "content": "[1]"}


def test_openai_without_a_key_sends_no_authorization():
    seen = []
    p = make("openai", [(200, {"choices": [{"message": {"content": "hi"}, "finish_reason": "stop"}]})], seen, key=None)
    p.chat("s", TURNS, TOOLS)
    assert "authorization" not in seen[0].headers


def test_bad_arguments_are_kept_for_the_loop_to_refuse():
    call = {"id": "c", "type": "function", "function": {"name": "variables", "arguments": "{not json"}}
    p = make("openai", [(200, {"choices": [{"message": {"tool_calls": [call]}, "finish_reason": "tool_calls"}]})], [])
    assert p.chat("s", TURNS, TOOLS)["calls"][0]["args"] is None


@pytest.mark.parametrize("provider,body", [
    ("anthropic", {"content": [{"type": "tool_use", "id": "t", "name": "variables", "input": {}}], "stop_reason": "max_tokens"}),
    ("anthropic", {"content": [{"type": "text", "text": "x"}], "stop_reason": "refusal"}),
    ("openai", {"choices": [{"message": {"tool_calls": [{"id": "c", "type": "function",
                                                         "function": {"name": "variables", "arguments": "{}"}}]},
                             "finish_reason": "length"}]}),
])
def test_a_cut_or_refused_turn_runs_no_tool(provider, body):
    r = make(provider, [(200, body)], []).chat("s", TURNS, TOOLS)
    assert r["calls"] == [] and r["note"]
    assert "tool_use" not in json.dumps(r["raw"]) and "tool_calls" not in json.dumps(r["raw"])


def test_models_listed():
    seen = []
    p = make("anthropic", [(200, {"data": [{"id": "a"}], "has_more": True, "last_id": "a"}),
                           (200, {"data": [{"id": "b"}], "has_more": False})], seen)
    assert p.models() == ["a", "b"] and "after_id=a" in str(seen[1].url)
    p = make("openai", [(200, {"object": "list", "data": [{"id": "m1"}, {"id": "m2"}]})], seen)
    assert p.models() == ["m1", "m2"] and str(seen[-1].url).endswith("/v1/models")


@pytest.mark.parametrize("provider", ["anthropic", "openai"])
def test_an_error_says_why_and_never_the_key(provider):
    p = make(provider, [(401, {"error": {"message": "invalid key sk-secret-123"}})], [])
    with pytest.raises(pv.ProviderError) as e:
        p.chat("s", TURNS, TOOLS)
    assert "401" in str(e.value) and "invalid key" in str(e.value) and "sk-secret-123" not in str(e.value)


def test_no_answer():
    def down(req):
        raise httpx.ConnectError("refused", request=req)
    p = pv.make({"provider": "openai", "model": "m", "base_url": "http://localhost:1/v1", "key": None},
                transport=httpx.MockTransport(down))
    with pytest.raises(pv.ProviderError, match="could not reach"):
        p.chat("s", TURNS, TOOLS)
