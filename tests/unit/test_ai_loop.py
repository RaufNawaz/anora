"""The conversation (anora.ai.loop) against a fake provider: a tool call waits for the researcher's grant, runs once
granted and its result goes back to the model; grants are honoured and expire as specified (once, session, always;
rows per dataset; editing and running code asked every time, running code with its warning and the file); every
call is recorded in analyses/ai.jsonl; prompts and replies and the key are nowhere in the project."""
from __future__ import annotations

import json
import shutil

import httpx
import pytest
import synthetic_project as sp
from test_server_analysis import make

from anora.ai import loop as lp
from anora.ai import record
from anora.ai import settings as st
from anora.analysis.log import events
from anora.workbench import files, set_language

KEY = "sk-very-secret-key-0042"
PROMPT = "Which variables are there? (a prompt that must not be stored)"


def call(name, args, cid="c1"):
    """An OpenAI-format reply asking for one tool."""
    return {"choices": [{"message": {"role": "assistant", "content": None, "tool_calls": [
        {"id": cid, "type": "function", "function": {"name": name, "arguments": json.dumps(args)}}]},
        "finish_reason": "tool_calls"}]}


def say(text):
    """An OpenAI-format reply with only text."""
    return {"choices": [{"message": {"role": "assistant", "content": text}, "finish_reason": "stop"}]}


class Fake:
    """A provider answering each request with the next reply, keeping what it was sent."""

    def __init__(self):
        self.replies, self.sent = [], []
        self.transport = httpx.MockTransport(self.handle)

    def handle(self, req):
        self.sent.append(json.loads(req.content) if req.content else {"get": str(req.url)})
        return httpx.Response(200, json=self.replies.pop(0))

    def results(self) -> list[dict]:
        """The tool results in the last request."""
        return [m for m in self.sent[-1]["messages"] if m["role"] == "tool"]


@pytest.fixture(scope="module")
def built(tmp_path_factory):
    return make(tmp_path_factory.mktemp("ai_loop"))


@pytest.fixture
def ai(built, tmp_path, monkeypatch):
    """A connected session on a copy of the project, the settings folder outside it; (session, fake, root)."""
    root = tmp_path / "p"
    shutil.copytree(built, root)
    monkeypatch.setenv(st.ENV_DIR, str(tmp_path / "settings"))
    for v in st.ENV_KEYS.values():
        monkeypatch.delenv(v, raising=False)
    st.save("openai", "model-1", "http://localhost:9/v1", KEY)
    st.acknowledge()
    fake = Fake()
    return lp.Session(root, fake.transport), fake, root


def test_not_before_connecting_and_reading_the_notice(ai):
    s, fake, _ = ai
    st.save("anthropic", "m", None, "k")                       # a new provider: its notice not yet read
    with pytest.raises(lp.AiError, match="notice"):
        s.send("hi")
    st.forget()
    with pytest.raises(lp.AiError, match="connect"):
        s.send("hi")
    assert fake.sent == []


def test_a_grant_for_the_session(ai):
    s, fake, root = ai
    fake.replies = [call("variables", {}), say("Five variables.")]
    s.send(PROMPT)
    p = s.state()["pending"]
    assert p["tool"] == "variables" and p["kind"] == 1 and p["scopes"] == ["once", "session", "always"]
    assert len(fake.sent) == 1                                  # nothing goes back before the researcher answers
    with pytest.raises(lp.AiError, match="answer"):
        s.send("again")
    s.answer("session")
    assert s.state()["pending"] is None and "welfare" in fake.results()[0]["content"]
    step = s.state()["steps"][1]["calls"][0]
    assert step["granted"] is True and "welfare" in step["sent"] and s.state()["steps"][-1]["text"] == "Five variables."
    fake.replies = [call("levels", {}, "c2"), say("Two levels.")]
    s.send("And the levels?")                                    # the same kind: no question this session
    assert s.state()["pending"] is None and fake.results()[-1]["tool_call_id"] == "c2"
    s.grants.end_session()                                       # a disconnect or a restart: asked again
    fake.replies = [call("levels", {}, "c3")]
    s.send("Once more")
    assert s.state()["pending"]["tool"] == "levels"
    rec = record.read(root)
    assert [(r["tool"], r["granted"], r["model"]) for r in rec] == [("variables", True, "model-1"), ("levels", True, "model-1")]


def test_refused_once_and_always(ai, tmp_path):
    s, fake, root = ai
    fake.replies = [call("checks", {}), say("Fine.")]
    s.send("checks?")
    s.answer("refuse")
    assert "refused" in fake.results()[0]["content"] and record.read(root)[-1]["granted"] is False
    fake.replies = [call("checks", {}), say("ok")]
    s.send("checks now?")
    s.answer("once")                                              # once: this call only
    fake.replies = [call("checks", {}), say("ok")]
    s.send("and again")
    s.answer("always")
    fake.replies = [call("checks", {}), say("ok")]
    lp.Session(root, fake.transport).send("a new server")          # always: remembered for this project
    assert fake.results()[0]["content"].startswith("[")
    assert (tmp_path / "settings" / "ai_grants.json").is_file()


def test_rows_are_asked_per_dataset(ai):
    s, fake, _ = ai
    fake.replies = [call("rows", {"dataset": "welfare", "column": "lights", "level": "2"}), say("ok")]
    s.send("rows")
    assert s.state()["pending"]["dataset"] == "welfare"
    s.answer("always")
    fake.replies = [call("rows", {"dataset": "welfare", "column": "lights", "level": "2"}), say("ok")]
    s.send("again")
    assert s.state()["pending"] is None
    fake.replies = [call("rows", {"dataset": "census", "column": "population", "level": "2"})]
    s.send("census")
    assert s.state()["pending"]["dataset"] == "census"


def code_file(root, body: str = "") -> str:
    """code/a.py at the fine level in a Python project, body after its table lines; its text."""
    set_language(root, "python")
    files.create(root, "code/a.py", sp.FINE_KEY)
    f = files.read(root, "code/a.py")
    text = f["text"] + body
    files.write(root, "code/a.py", text, f["sha256"])
    return text


def test_editing_and_running_code_are_asked_every_time(ai):
    s, fake, root = ai
    new = code_file(root) + "print('ran')\n"
    fake.replies = [call("write_file", {"path": "code/a.py", "text": new})]
    s.send("edit")
    p = s.state()["pending"]
    assert p["scopes"] == ["once"] and "+print('ran')" in p["file"]["diff"]
    with pytest.raises(ValueError, match="at most"):
        s.answer("session")
    fake.replies = [say("written"), call("run_file", {"path": "code/a.py"}, "c2")]
    s.answer("once")
    assert files.read(root, "code/a.py")["text"] == new
    s.send("run it")
    p = s.state()["pending"]
    assert p["kind"] == 7 and p["warning"] == lp.KIND7 and p["file"]["text"] == new and p["scopes"] == ["once"]
    fake.replies = [say("ran"), call("run_file", {"path": "code/a.py"}, "c3")]
    s.answer("once")
    assert events(root, "code-run")[-1]["via"] == "ai:openai/model-1" and "ran" in fake.results()[-1]["content"]
    s.send("run it again")
    assert s.state()["pending"]["kind"] == 7                     # never granted beyond one run
    assert s.state()["pending"]["file"]["diff"] == ""             # unchanged since the researcher last saw it


def test_an_edit_accepted_after_the_file_changed_does_not_overwrite_it(ai):
    # The researcher accepts the diff against the file as it was shown; their save in between is kept.
    s, fake, root = ai
    base = code_file(root)
    fake.replies = [call("write_file", {"path": "code/a.py", "text": base + "print('ai')\n"})]
    s.send("edit")
    mine = base + "print('mine')\n"
    files.write(root, "code/a.py", mine, files.sha256(base.encode()))
    fake.replies = [say("not written")]
    s.answer("once")
    assert files.read(root, "code/a.py")["text"] == mine
    assert "changed on disk" in s.state()["steps"][1]["calls"][0]["sent"]
    fake.replies = [call("write_file", {"path": "code/b.py", "text": "x = 1\n"}, "c2")]
    s.send("a new file")
    files.write(root, "code/b.py", "mine = 1\n", None)               # made in between: not overwritten either
    fake.replies = [say("not written")]
    s.answer("once")
    assert files.read(root, "code/b.py")["text"] == "mine = 1\n"


def test_a_bad_call_goes_back_as_an_error_without_asking(ai):
    s, fake, root = ai
    fake.replies = [call("seal_plan", {}), call("describe", {"nope": 1}, "c2"), say("sorry")]
    s.send("seal it")
    assert s.state()["pending"] is None
    assert "no tool" in json.dumps(fake.sent[1]["messages"]) and "describe takes" in fake.results()[-1]["content"]
    assert [r["granted"] for r in record.read(root)] == [False, False]


def test_a_new_provider_ends_the_session(ai):
    s, fake, _ = ai
    fake.replies = [call("variables", {}), say("ok")]
    s.send("x")
    s.answer("session")
    st.save("openai", "model-1", "http://localhost:10/v1", KEY)
    st.acknowledge()
    fake.replies = [call("variables", {})]
    s.send("y")
    assert len(s.state()["steps"]) == 2 and s.state()["pending"]["tool"] == "variables"


def test_the_provider_failing_is_a_note(ai):
    s = ai[0]
    s.transport = httpx.MockTransport(lambda req: httpx.Response(500, json={"error": {"message": f"down {KEY}"}}))
    with pytest.raises(lp.providers.ProviderError):
        s.send("hello")
    assert "500" in s.state()["steps"][-1]["text"] and KEY not in json.dumps(s.state())


def test_the_model_is_stopped_after_max_rounds(ai, monkeypatch):
    s, fake, _ = ai
    monkeypatch.setattr(lp, "MAX_ROUNDS", 2)
    s.grants.grant(1, "session")
    fake.replies = [call("levels", {}, "a"), call("levels", {}, "b"), call("levels", {}, "c")]
    s.send("loop")
    assert "Stopped after 2" in s.state()["steps"][-1]["text"] and len(fake.sent) == 2


def test_after_a_whole_conversation_the_project_holds_no_key_and_no_prompt(ai, tmp_path, monkeypatch):
    s, fake, root = ai
    monkeypatch.setenv(st.ENV_KEYS["openai"], KEY)              # where a script the AI runs could look for it
    code_file(root, "import os\nprint('KEY', os.environ.get('OPENAI_API_KEY'))\n")
    fake.replies = [call("variables", {}), call("describe", {"keys": ["lights"], "unit": sp.FINE_KEY}, "c2"),
                    call("run_test", {"statement": "Shrines and welfare", "outcome": "welfare", "x": ["n_shrines"],
                                      "signs": "+"}, "c3"),
                    call("run_file", {"path": "code/a.py"}, "c4"), say("THE-REPLY-TEXT")]
    s.send(PROMPT)
    for choice in ("always", "session", "session", "once"):
        s.answer(choice)
    assert s.state()["steps"][-1]["text"] == "THE-REPLY-TEXT"
    entry = json.loads((root / "analyses" / "log.jsonl").read_text(encoding="utf-8").splitlines()[-1])
    assert entry["via"] == "ai:openai/model-1"
    assert "KEY None" in fake.sent[-1]["messages"][-1]["content"] and KEY not in json.dumps(fake.sent)
    for f in root.rglob("*"):
        if f.is_file():
            b = f.read_bytes()
            assert KEY.encode() not in b and b"must not be stored" not in b and b"THE-REPLY-TEXT" not in b, f
    assert KEY not in json.dumps(s.state()) and KEY not in json.dumps(st.public(st.load()))
    assert KEY in (tmp_path / "settings" / st.FILE).read_text(encoding="utf-8")       # where it is kept


def test_in_the_background(ai):
    s, fake, _ = ai
    s.grants.grant(1, "session")
    fake.replies = [call("levels", {}), say("done")]
    s.send("bg", wait=False)
    for _ in range(200):
        if not s.state()["busy"]:
            break
        import time
        time.sleep(0.02)
    assert s.state()["steps"][-1]["text"] == "done"


def test_the_page_is_sent_what_it_shows_of_a_long_result(ai):
    s = ai[0]
    s.steps = [{"role": "assistant", "text": "", "calls": [{"sent": "x" * (lp.SHOWN + 10)}, {"sent": None}]}]
    calls = s.state()["steps"][0]["calls"]
    assert calls[0]["sent"] == "x" * lp.SHOWN + "…" and calls[1]["sent"] is None
    assert len(s.steps[0]["calls"][0]["sent"]) == lp.SHOWN + 10            # kept whole for the provider
