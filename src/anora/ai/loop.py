"""The conversation with the AI, one per server: the researcher writes, the model answers or asks for tools, and
each tool call either runs (its kind already granted) or waits for the researcher's answer (pending) before it
runs or is refused. Every call is recorded (anora.ai.record) and shown under its step: what the AI asked to do and
what was sent back.

The conversation is kept in memory only: prompts and replies are never written to the project. A change of
provider starts it again and ends the session's grants (the notice is shown again too; anora.ai.settings).
Editing code (kind 6) shows the diff and running code (kind 7) shows the file, with what changed since the
researcher last saw it, every time.

A model turn stopped by a limit (a 429, a 408, the network: providers.ProviderError.limit) is asked again by itself
after the wait the limit names, at most resume.AUTO_TRIES times, with the countdown in state()["waiting"] and Stop
(stop_wait); otherwise, or once stopped, the conversation is resumable: resume() asks the same turn again. It is the
conversation in memory that is resumed; nothing is written to the project (PLAN_1_0 RESUME).
"""
from __future__ import annotations

import difflib
import threading
import time
from pathlib import Path

from anora import resume
from anora.ai import grants as gr
from anora.ai import providers, record, settings, tools

MAX_ROUNDS = 25              # model turns per message: a model that only ever asks for tools stops here
SHOWN = 4000                 # characters of what a call sent back that the page shows (web/src/Ai.tsx's SHOWN)
SYSTEM = (
    "You help a researcher with an Anora project: a country's administrative units, datasets matched to them, and "
    "conjectures tested by regression with every test logged. Use the tools to look before you answer; every tool "
    "call is shown to the researcher, and most need their permission, which they may refuse. Some acts are only "
    "the researcher's: confirming or rejecting a match, sealing or amending a plan, hiding a test, deleting data, "
    "exporting, and keeping a variable a run made. For those, say what you would do and let them do it. A test you "
    "run is logged and counts in the multiple-testing family, so run one only when asked. Never word a result "
    "causally. Blinded variables are refused to you as they are to the researcher.")
KIND7 = ("A script can read and print any row of any dataset, so running it lets the AI see whatever the script "
         "prints, whatever else you have granted.")


class AiError(ValueError):
    """A request the conversation cannot take now (nothing pending, not connected, the notice not read)."""


class Session:
    """The conversation for one project folder. transport: the tests' fake HTTP transport (None: the network)."""

    def __init__(self, project_dir, transport=None):
        """No conversation yet; the project's grants as stored."""
        self.folder, self.transport = Path(project_dir), transport
        self.grants = gr.Grants(project_dir)
        self.lock = threading.Lock()
        self.provider_id: str | None = None
        self.busy = False                    # a model turn or a tool is running (in the background, from the routes)
        self.clear()

    def clear(self) -> None:
        """Start the conversation again (the grants stay)."""
        self.turns: list[dict] = []          # what the provider is sent (anora.ai.providers' form)
        self.steps: list[dict] = []          # what the page shows
        self.queue: list[dict] = []          # this model turn's calls not yet answered
        self.results: list[dict] = []        # and the results of those that were
        self.pending: dict | None = None
        self.seen: dict[str, str] = {}       # code file -> its text when the researcher last saw it
        self.waiting: dict | None = None     # a limit being waited out: {until, why, try, of}
        self.resumable = False               # a turn stopped by a limit: resume() asks it again
        self.stopping = False

    def state(self) -> dict:
        """The conversation as the page shows it: what each call sent back cut to SHOWN characters (the provider had
        it whole), as the page polls this while the AI works."""
        def cut(c: dict) -> dict:
            return {**c, "sent": c["sent"][:SHOWN] + "…"} if c["sent"] and len(c["sent"]) > SHOWN else c
        steps = [{**s, "calls": [cut(c) for c in s["calls"]]} if s.get("calls") else s for s in self.steps]
        w = self.waiting
        waiting = None if w is None else {"wait": max(0.0, round(w["until"] - time.time(), 1)), "why": w["why"],
                                          "try": w["try"], "of": w["of"]}
        return {"steps": steps, "pending": self.pending, "busy": self.busy, "waiting": waiting,
                "resumable": self.resumable and not self.busy}

    def _cfg(self) -> dict:
        """The connection; a new provider or address ends the session's grants and the conversation."""
        cfg = settings.load()
        if cfg is None:
            raise AiError("no AI is connected; connect one first")
        if not settings.public(cfg)["noticed"]:
            raise AiError("read the notice of what is sent to the provider first")
        if self.provider_id != (pid := f"{cfg['provider']} {cfg['base_url']}"):
            if self.provider_id is not None:
                self.grants.end_session()
                self.clear()
            self.provider_id = pid
        return cfg

    def send(self, text: str, wait: bool = True) -> None:
        """The researcher's message; the model then answers or asks for tools, until it is done or a grant is
        needed. wait False: that goes on in a thread and the page polls state(). With wait, providers.ProviderError
        when the provider fails (it is a note in the steps either way)."""
        with self.lock:
            self.idle()
            if not isinstance(text, str) or not text.strip():
                raise AiError("write a message")
            cfg = self._cfg()
            if self.pending is not None:
                raise AiError("answer the AI's request first")
            self.turns.append({"role": "user", "text": text})
            self.steps.append({"role": "user", "text": text})
            self.resumable = False
            self._go(lambda: self._advance(cfg), wait)

    def resume(self, wait: bool = True) -> None:
        """Ask again the model turn a limit stopped, from the conversation as it is (PLAN_1_0 RESUME)."""
        with self.lock:
            self.idle()
            cfg = self._cfg()
            if not self.resumable:
                raise AiError("there is no stopped turn to resume")
            self.resumable = False
            self._go(lambda: self._advance(cfg), wait)

    def stop_wait(self) -> None:
        """Stop waiting out a limit: the turn is not asked again until resume()."""
        if self.waiting is not None:
            self.stopping = True

    def _chat(self, provider) -> dict:
        """One model turn; a limit that says when it ends is waited out (self.waiting) and the turn asked again, at
        most resume.AUTO_TRIES times; else, or when stopped, the ProviderError, the conversation resumable."""
        tries = 0
        while True:
            try:
                return provider.chat(SYSTEM, self.turns, [t.schema() for t in tools.TOOLS.values()])
            except providers.ProviderError as e:
                if not (resume.waits(e.limit) and tries < resume.AUTO_TRIES):
                    self.resumable = e.limit is not None
                    raise
                tries += 1
                self.waiting = {"until": time.time() + float(e.limit["wait"]), "why": e.limit["why"], "try": tries,
                                "of": resume.AUTO_TRIES}
                try:
                    while time.time() < self.waiting["until"] and not self.stopping:
                        time.sleep(0.1)
                finally:
                    stopped, self.waiting, self.stopping = self.stopping, None, False
                if stopped:
                    self.resumable = True
                    raise providers.ProviderError(f"Stopped while waiting: {e}", e.limit) from None

    def answer(self, choice: str, wait: bool = True) -> None:
        """The researcher's answer to the pending request: "refuse", or a scope ("once", "session", "always")
        within the kind's limit. The call then runs (or is refused) and the conversation goes on, as in send."""
        with self.lock:
            self.idle()
            cfg = self._cfg()
            if self.pending is None:
                raise AiError("the AI is not asking for anything")
            view, p = self.queue[0], self.pending
            if choice != "refuse":
                self.grants.grant(p["kind"], choice, p["dataset"])          # ValueError beyond the kind's limit
                if p.get("file") and p["file"].get("shown") is not None:
                    self.seen[p["file"]["path"]] = p["file"]["shown"]
            # An edit is accepted as the diff against the file as shown: written only onto that version ("" when
            # there was none), so a change saved in between is a conflict, not lost.
            base = (p["file"]["sha256"] or "") if p["kind"] == 6 else None
            self.queue.pop(0)
            self.pending = None
            self._go(lambda: (self._run(view, cfg, choice != "refuse", base), self._advance(cfg)), wait)

    def idle(self) -> None:
        """AiError while a turn is still running."""
        if self.busy:
            raise AiError("the AI is still answering; wait for it")

    def _go(self, work, wait: bool) -> None:
        """Do work now (wait) or in a thread, busy meanwhile; called holding self.lock."""
        self.busy = True
        if wait:
            try:
                work()
            finally:
                self.busy = False
            return

        def run():
            try:
                work()
            except Exception as e:  # noqa: BLE001 - nobody waits on the thread: the page reads the note
                if not isinstance(e, providers.ProviderError):          # _advance already noted a provider's error
                    self.steps.append({"role": "note", "text": f"{type(e).__name__}: {e}"})
            finally:
                self.busy = False
        threading.Thread(target=run, daemon=True).start()

    def _advance(self, cfg: dict) -> None:
        """Run the calls that need no answer, send their results, and ask the model again, until it answers
        without a call, a call needs the researcher, or MAX_ROUNDS model turns have passed."""
        provider, rounds = providers.make(cfg, self.transport), 0
        while True:
            while self.queue:
                view = self.queue[0]
                ask = self._ask(view)
                if ask is not None:
                    self.pending = ask
                    return
                self.queue.pop(0)
                self._run(view, cfg, True)
            if self.results:
                self.turns.append({"role": "results", "results": self.results})
                self.results = []
            elif self.turns[-1]["role"] == "assistant":
                return
            if rounds == MAX_ROUNDS:
                self.steps.append({"role": "note", "text": f"Stopped after {MAX_ROUNDS} turns of the model; write again to go on."})
                return
            rounds += 1
            try:
                reply = self._chat(provider)
            except providers.ProviderError as e:
                self.steps.append({"role": "note", "text": str(e)})
                raise
            self.turns.append({"role": "assistant", "text": reply["text"], "raw": reply["raw"]})
            calls = [{"id": c["id"], "tool": c["name"], "args": c["args"], "granted": None, "sent": None, "error": False,
                      "kind": tools.TOOLS[c["name"]].kind if c["name"] in tools.TOOLS else None} for c in reply["calls"]]
            self.steps.append({"role": "assistant", "text": reply["text"], "note": reply["note"], "calls": calls})
            self.queue = list(calls)          # a copy: the step keeps every call as it is answered

    def _ask(self, view: dict) -> dict | None:
        """What to ask the researcher before view's call runs, or None when it may run now (its kind is granted,
        or it is malformed and only an error goes back)."""
        tool = tools.TOOLS.get(view["tool"])
        if tool is None or tools.problem(tool, view["args"]) is not None:
            return None
        dataset = view["args"].get(tool.dataset) if tool.dataset else None
        if tool.kind not in (6, 7) and self.grants.allowed(tool.kind, dataset):
            return None
        ask = {"id": view["id"], "tool": tool.name, "kind": tool.kind, "text": gr.KINDS[tool.kind], "args": view["args"],
               "dataset": dataset, "scopes": gr.scopes(tool.kind), "warning": KIND7 if tool.kind == 7 else None,
               "file": None}
        if tool.path:
            ask["file"] = self._file(view["args"][tool.path], view["args"].get("text") if tool.kind == 6 else None)
        return ask

    def _file(self, path: str, new: str | None) -> dict:
        """The file a code call names, for the prompt: kind 6, the diff from the file now to new; kind 7, its text
        and the diff from when the researcher last saw it. shown: the text they will have seen once they answer;
        sha256: the file's on disk as shown (None when there was none)."""
        try:
            from anora.workbench import files
            f = files.read(self.folder, path)
            now, sha = f["text"], f["sha256"]
        except Exception as e:  # noqa: BLE001 - a new file, or one that cannot be read: the prompt says so
            if new is None:
                return {"path": path, "text": None, "diff": None, "shown": None, "sha256": None, "error": str(e)}
            now, sha = "", None
        before, after = (now, new) if new is not None else (self.seen.get(path), now)
        diff = None if before is None else "".join(difflib.unified_diff(
            before.splitlines(keepends=True), after.splitlines(keepends=True), f"{path} (before)", f"{path} (after)"))
        return {"path": path, "text": now if new is None else None, "diff": diff, "shown": after, "sha256": sha,
                "error": None}

    def _run(self, view: dict, cfg: dict, granted: bool, base: str | None = None) -> None:
        """Run view's call (or refuse it), record it, and keep its result for the model. base: an edit's
        base_sha256, in place of the model's."""
        tool = tools.TOOLS.get(view["tool"])
        why = f"no tool {view['tool']!r}" if tool is None else tools.problem(tool, view["args"])
        if why is not None:
            sent, err, granted = why, True, False
        elif not granted:
            sent, err = "The researcher refused this request.", True
        else:
            from anora.api import Project
            args = view["args"] if base is None else {**view["args"], "base_sha256": base or None}   # "": no file
            sent, err = tools.call(tool, Project(self.folder), args, f"ai:{cfg['provider']}/{cfg['model']}")
        view.update(granted=granted, sent=sent, error=err)
        self.results.append({"id": view["id"], "content": sent, "error": err})
        record.note(self.folder, cfg, view["tool"], view["args"], granted)
