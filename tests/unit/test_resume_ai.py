"""A model turn stopped by a limit (a 429, a 408, the network) is asked again by itself after the wait it names, a few
times at most, with a countdown and Stop; otherwise the conversation offers Resume; a refusal is never asked again
(PLAN_1_0 RESUME). Against a fake provider; nothing is written to the project."""
from __future__ import annotations

import threading
import time

import httpx
import pytest
from test_ai_loop import KEY, Fake, ai, built, say  # noqa: F401 - fixtures

from anora import resume
from anora.ai import loop as lp


class Limits(Fake):
    """A provider answering first with the given statuses (and Retry-After), then with its replies."""

    def __init__(self, first: list[tuple[int, str | None]]):
        super().__init__()
        self.first = list(first)

    def handle(self, req):
        if self.first:
            status, after = self.first.pop(0)
            self.sent.append({"limited": status})
            return httpx.Response(status, json={"error": {"message": "slow down"}},
                                  headers={"Retry-After": after} if after else {})
        return super().handle(req)


def test_a_429_with_retry_after_is_waited_out_and_the_turn_asked_again(ai):  # noqa: F811 - the fixture
    s = ai[0]
    fake = Limits([(429, "1"), (429, "1")])
    fake.replies = [say("answered")]
    s.transport = fake.transport
    seen = []
    t = threading.Thread(target=lambda: s.send("hello"))
    t0 = time.time()
    t.start()
    while t.is_alive():
        if (w := s.state()["waiting"]) is not None:
            seen.append((w["why"], w["try"], w["of"]))
        time.sleep(0.02)
    assert s.state()["steps"][-1]["text"] == "answered" and time.time() - t0 >= 1.9
    assert ("rate", 1, resume.AUTO_TRIES) in seen and ("rate", 2, resume.AUTO_TRIES) in seen
    assert s.state()["waiting"] is None and s.state()["resumable"] is False


def test_a_429_without_retry_after_stops_the_turn_with_resume(ai):  # noqa: F811 - the fixture
    s = ai[0]
    fake = Limits([(429, None)])
    fake.replies = [say("after resume")]
    s.transport = fake.transport
    with pytest.raises(lp.providers.ProviderError):
        s.send("hello")
    st = s.state()
    assert st["resumable"] and "429" in st["steps"][-1]["text"] and KEY not in str(st)
    s.resume()
    assert s.state()["steps"][-1]["text"] == "after resume" and not s.state()["resumable"]
    assert [m for m in fake.sent[-1]["messages"] if m["role"] == "user"][-1]["content"] == "hello"
    with pytest.raises(lp.AiError, match="no stopped turn"):
        s.resume()


def test_stop_during_the_countdown_leaves_the_turn_for_resume(ai):  # noqa: F811 - the fixture
    s = ai[0]
    fake = Limits([(429, "30")])
    fake.replies = [say("resumed")]
    s.transport = fake.transport
    s.send("hello", wait=False)
    end = time.time() + 10
    while s.state()["waiting"] is None and time.time() < end:
        time.sleep(0.02)
    assert 0 < s.state()["waiting"]["wait"] <= 30
    s.stop_wait()
    while s.state()["busy"] and time.time() < end:
        time.sleep(0.02)
    assert s.state()["resumable"] and s.state()["steps"][-1]["text"].startswith("Stopped while waiting")
    s.resume()
    assert s.state()["steps"][-1]["text"] == "resumed"


def test_a_refusal_is_not_asked_again(ai):  # noqa: F811 - the fixture
    s = ai[0]
    fake = Limits([(403, None)])
    s.transport = fake.transport
    with pytest.raises(lp.providers.ProviderError):
        s.send("hello")
    assert not s.state()["resumable"] and len(fake.sent) == 1


def test_the_network_dropping_is_waited_out(ai, monkeypatch):  # noqa: F811 - the fixture
    s = ai[0]
    monkeypatch.setattr(resume, "NETWORK_WAIT_S", 0.2)
    n = {"calls": 0}
    good = Fake()
    good.replies = [say("back")]

    def flaky(req):
        n["calls"] += 1
        if n["calls"] == 1:
            raise httpx.ConnectError("no route")
        return good.handle(req)
    s.transport = httpx.MockTransport(flaky)
    s.send("hello")
    assert s.state()["steps"][-1]["text"] == "back" and n["calls"] == 2


@pytest.mark.parametrize("error", [httpx.ProxyError, httpx.UnsupportedProtocol, httpx.ConnectError])
def test_a_proxy_that_refuses_or_an_address_httpx_cannot_use_is_never_asked_again(error):
    def fail(req):
        raise error("no", request=req)
    p = lp.providers.make({"provider": "openai", "model": "m", "base_url": "http://localhost:1/v1", "key": None},
                          transport=httpx.MockTransport(fail))
    with pytest.raises(lp.providers.ProviderError) as e:
        p.models()
    assert resume.waits(resume.limit_of(e.value)) is (error is httpx.ConnectError)
