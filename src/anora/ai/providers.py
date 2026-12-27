"""Two provider adapters over httpx, behind one small interface (no SDK: httpx is already in the server extra).

    p = make(cfg)                       # cfg as anora.ai.settings.load() gives it
    reply = p.chat(system, turns, tools)
    p.models()                          # the model names the provider lists; none is hard-coded here

turns, in Anora's own form, oldest first:
    {"role": "user", "text": str}
    {"role": "assistant", "text": str, "raw": the provider's own reply, sent back unchanged}
    {"role": "results", "results": [{"id": call id, "content": str, "error": bool}]}
tools: [{"name", "description", "input_schema"}] (a JSON schema each).
reply: {"text", "calls": [{"id", "name", "args": dict, or None when the model's arguments were not JSON}],
        "raw", "note": why the turn ended early, or None}

Anthropic: POST {base}/v1/messages, headers x-api-key and anthropic-version; the reply's content blocks are kept
whole, thinking blocks included, because they must go back unchanged. OpenAI-compatible (OpenAI, other hosted
servers with that format, a model on this machine): POST {base}/chat/completions with "Authorization: Bearer" (none
without a key), tools as {"type": "function", "function": {name, description, parameters}}, results as "tool"
messages. Read from each provider's documentation on 11 December 2026.

Each request is a line of the network ledger (anora.ledger): host, method, status, body bytes and "AI: a model turn" or
"AI: the list of models"; never the prompt, the reply, the path or the key. Requests go through the OS's proxy, a PAC
file's choice included, and trust the OS's certificate store (anora.netsettings).

A 429 or 408 answer, or no answer at all, is a ProviderError carrying `limit` (anora.resume; PLAN_1_0 RESUME), with
Retry-After's seconds when the provider sent it: anora.ai.loop waits it out and asks again.

A turn cut off at the token limit or refused carries no calls (their arguments may be cut short), and its tool
requests are left out of raw so the next request is not refused for a call without a result.
"""
from __future__ import annotations

import json

import httpx

from anora import ledger, netsettings, resume
from anora.ai import settings

ANTHROPIC_VERSION = "2026-10-21"
MAX_TOKENS = 16000         # Anthropic's limit per reply; OpenAI-compatible servers keep their own default
TIMEOUT = httpx.Timeout(300.0, connect=10.0)     # a long turn of a large model takes minutes


class ProviderError(RuntimeError):
    """The provider could not be reached or answered with an error; the message never holds the key. limit: a 429 or
    408 answer, or no answer (the network), as anora.resume reads it, so the turn may be asked again; else None."""

    def __init__(self, message: str, limit: dict | None = None):
        """The sentence, and the limit it is (anora.resume), if any."""
        super().__init__(message)
        self.limit = limit


class Provider:
    """One connection: the provider's address, model and key (transport: the tests' fake). Each request opens and
    closes its own httpx client, so no connection is left open between turns."""

    def __init__(self, cfg: dict, transport: httpx.BaseTransport | None = None):
        """Hold cfg's address, model and key; transport None uses the network."""
        self.base, self.model, self.key = cfg["base_url"].rstrip("/"), cfg["model"], cfg.get("key")
        self.transport = transport

    def _call(self, method: str, url: str, body: dict | None = None) -> dict:
        """The JSON answer to one request; ProviderError for no answer, an error status or an answer not JSON."""
        action = "AI: a model turn" if method == "POST" else "AI: the list of models"
        try:
            net = {} if self.transport else {"proxy": netsettings.proxy_for(url), "verify": netsettings.ssl_context()}
            with httpx.Client(transport=self.transport, timeout=TIMEOUT, trust_env=False, **net) as client:
                r = client.request(method, url, headers=self.headers(), json=body)
        except (httpx.HTTPError, httpx.InvalidURL, ValueError) as e:     # ValueError: a proxy httpx cannot use
            ledger.request(method, url, action, error=type(e).__name__)
            lim = {"why": "network", "wait": resume.NETWORK_WAIT_S, "status": None} \
                if isinstance(e, httpx.TransportError) and not isinstance(e, (httpx.ProxyError, httpx.UnsupportedProtocol)) \
                else None       # no answer; not a URL, a proxy that refuses or one httpx cannot use: never asked again
            raise ProviderError(f"could not reach {self.base}: {self._scrub(str(e))}", lim) from None
        ledger.request(method, url, action, status=r.status_code, sent=len(r.request.content), received=len(r.content))
        try:
            data = r.json()
        except ValueError:
            data = None
        if r.status_code >= 400:
            err = data.get("error") if isinstance(data, dict) else None
            msg = err.get("message") if isinstance(err, dict) else err if isinstance(err, str) else r.text[:300]
            wait = resume.retry_after(r.headers.get("Retry-After"))
            lim = {"why": "rate", "wait": wait, "status": 429} if r.status_code == 429 else {
                "why": "network", "wait": resume.NETWORK_WAIT_S if wait is None else wait, "status": 408} \
                if r.status_code == 408 else None
            raise ProviderError(f"{self.base} answered {r.status_code}: {self._scrub(str(msg))}", lim)
        if not isinstance(data, dict):
            raise ProviderError(f"{self.base} did not answer with JSON")
        return data

    def _scrub(self, text: str) -> str:
        """text with the key, should a provider repeat it, replaced."""
        return text.replace(self.key, "[the key]") if self.key else text

    def headers(self) -> dict:
        """The provider's request headers."""
        raise NotImplementedError

    def chat(self, system: str, turns: list[dict], tools: list[dict]) -> dict:
        """One model turn on the conversation so far (see the module's docstring)."""
        raise NotImplementedError

    def models(self) -> list[str]:
        """The names of the models the provider lists."""
        raise NotImplementedError


class Anthropic(Provider):
    """Anthropic's Messages API."""

    def headers(self) -> dict:
        """x-api-key and the API version."""
        return {"x-api-key": self.key or "", "anthropic-version": ANTHROPIC_VERSION, "content-type": "application/json"}

    def chat(self, system: str, turns: list[dict], tools: list[dict]) -> dict:
        """POST /v1/messages; tool_use blocks are the calls."""
        msgs = []
        for t in turns:
            if t["role"] == "user":
                msgs.append({"role": "user", "content": t["text"]})
            elif t["role"] == "assistant":
                msgs.append({"role": "assistant", "content": t["raw"]})
            else:
                msgs.append({"role": "user", "content": [
                    {"type": "tool_result", "tool_use_id": r["id"], "content": r["content"], **({"is_error": True} if r["error"] else {})}
                    for r in t["results"]]})
        data = self._call("POST", f"{self.base}/v1/messages", {"model": self.model, "max_tokens": MAX_TOKENS,
                                                              "system": system, "messages": msgs, "tools": tools})
        content = data.get("content") or []
        text = "\n".join(b.get("text", "") for b in content if b.get("type") == "text")
        calls = [{"id": b["id"], "name": b["name"], "args": b.get("input") if isinstance(b.get("input"), dict) else None}
                 for b in content if b.get("type") == "tool_use"]
        stop = data.get("stop_reason")
        if stop in ("max_tokens", "refusal"):
            note = "the reply reached its length limit" if stop == "max_tokens" else "the model declined to answer"
            return {"text": text, "calls": [], "note": note, "raw": [b for b in content if b.get("type") != "tool_use"]}
        return {"text": text, "calls": calls, "note": None, "raw": content}

    def models(self) -> list[str]:
        """GET /v1/models, page by page."""
        out, after = [], None
        while True:
            data = self._call("GET", f"{self.base}/v1/models?limit=1000" + (f"&after_id={after}" if after else ""))
            out += [m["id"] for m in data.get("data") or []]
            if not data.get("has_more") or not data.get("last_id"):
                return out
            after = data["last_id"]


class OpenAICompatible(Provider):
    """The OpenAI chat completions format, as OpenAI and many other servers (local ones included) speak it."""

    def headers(self) -> dict:
        """A bearer token when there is a key (a model on this machine may need none)."""
        return {"content-type": "application/json", **({"authorization": f"Bearer {self.key}"} if self.key else {})}

    def chat(self, system: str, turns: list[dict], tools: list[dict]) -> dict:
        """POST /chat/completions; the message's tool_calls are the calls."""
        msgs = [{"role": "system", "content": system}]      # "system", not "developer": local servers know only it
        for t in turns:
            if t["role"] == "user":
                msgs.append({"role": "user", "content": t["text"]})
            elif t["role"] == "assistant":
                msgs.append(t["raw"])
            else:
                msgs += [{"role": "tool", "tool_call_id": r["id"], "content": r["content"]} for r in t["results"]]
        data = self._call("POST", f"{self.base}/chat/completions", {
            "model": self.model, "messages": msgs,
            "tools": [{"type": "function", "function": {"name": t["name"], "description": t["description"],
                                                        "parameters": t["input_schema"]}} for t in tools]})
        choice = (data.get("choices") or [{}])[0]
        m = choice.get("message") or {}
        raw = {"role": "assistant", "content": m.get("content"), **({"tool_calls": m["tool_calls"]} if m.get("tool_calls") else {})}
        if choice.get("finish_reason") in ("length", "content_filter"):
            note = "the reply reached its length limit" if choice["finish_reason"] == "length" else "the reply was filtered"
            return {"text": m.get("content") or "", "calls": [], "note": note,
                    "raw": {"role": "assistant", "content": m.get("content")}}
        calls = []
        for c in m.get("tool_calls") or []:
            try:                        # the arguments are a JSON string the model wrote: it may not parse
                args = json.loads(c["function"]["arguments"] or "{}")
            except (ValueError, TypeError):
                args = None
            calls.append({"id": c["id"], "name": c["function"]["name"], "args": args if isinstance(args, dict) else None})
        return {"text": m.get("content") or "", "calls": calls, "note": None, "raw": raw}

    def models(self) -> list[str]:
        """GET /models."""
        return [m["id"] for m in self._call("GET", f"{self.base}/models").get("data") or []]


def make(cfg: dict, transport: httpx.BaseTransport | None = None) -> Provider:
    """The adapter for cfg["provider"]."""
    if cfg["provider"] not in settings.PROVIDERS:
        raise ProviderError(f"no provider {cfg['provider']!r}")
    return (Anthropic if cfg["provider"] == "anthropic" else OpenAICompatible)(cfg, transport)
