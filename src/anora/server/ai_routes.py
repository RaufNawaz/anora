"""The optional AI's endpoints (a project only; anora.ai). Off until the researcher connects one; the key goes to
the OS keychain, or the user's settings folder where there is none (anora.ai.settings), and is never sent back, only
where it comes from.

    GET  /api/ai              {connection (null when none; never the key), keychain (the name of the system's, or null),
                              providers, kinds, grants, steps, pending, busy}
    POST /api/ai/connect      {provider, model, base_url?, key?}: key null keeps the stored one (or the environment's)
    POST /api/ai/disconnect   the settings file and the key deleted; the session's grants and the conversation end
    POST /api/ai/notice       the researcher has read the one sentence of what is sent to the provider
    POST /api/ai/models       {models}: the names the connected provider lists
    POST /api/ai/message      {text}: 202; the model answers in the background (poll GET /api/ai)
    POST /api/ai/answer       {choice: "refuse" | "once" | "session" | "always"}: the pending request's answer; 202
    POST /api/ai/resume       the model turn a limit (a 429, the network) stopped asked again; 202 (PLAN_1_0 RESUME)
    POST /api/ai/stop         a limit no longer waited out: the turn waits for Resume
    POST /api/ai/revoke       {kind, dataset?}: a grant switched off
    POST /api/ai/clear        the conversation started again (the grants stay)

Every one but GET calls a provider, stores the key or runs a tool, so each is a POST behind the write guard. 409 for a
request the conversation cannot take now, 422 for a bad one, 502 when the provider fails.
"""
from __future__ import annotations

from pathlib import Path
from typing import Annotated, Any

from fastapi import Body, FastAPI, HTTPException
from fastapi.responses import JSONResponse

from anora.ai import grants as gr
from anora.ai import loop, providers, settings


def add_ai_routes(app: FastAPI, project_dir) -> None:
    """Register the endpoints above; the one conversation is app.state.ai (None for a bare frame)."""
    root = Path(project_dir) if project_dir is not None else None
    app.state.ai = loop.Session(root) if root is not None else None

    def need() -> loop.Session:
        """The project's conversation, or 404 when a bare frame folder is served."""
        if app.state.ai is None:
            raise HTTPException(404, detail="the AI works on a project; this server is serving a frame folder")
        return app.state.ai

    def obj(body) -> dict:
        """The body as a dict, or 422."""
        if not isinstance(body, dict):
            raise HTTPException(422, detail="send a JSON object")
        return body

    def state(code: int = 200):
        """Everything the panel shows, never the key."""
        s = need()
        out = {"connection": settings.public(settings.load()), "keychain": settings.keychain_label(),
               "providers": [{"key": p, "label": settings.LABEL[p], "default_url": settings.DEFAULT_URL[p],
                              "env": settings.ENV_KEYS[p]} for p in settings.PROVIDERS],
               "kinds": {k: {"text": t, "scopes": gr.scopes(k)} for k, t in gr.KINDS.items()},
               "grants": s.grants.listing(), **s.state()}
        return JSONResponse(out, status_code=code) if code != 200 else out

    def guarded(fn, *args):
        """fn(*args): an AiError as 409, a ValueError as 422."""
        try:
            return fn(*args)
        except loop.AiError as e:
            raise HTTPException(409, detail=str(e)) from None
        except ValueError as e:
            raise HTTPException(422, detail=str(e)) from None

    @app.get("/api/ai")
    def get_ai():
        """The connection, the grants and the conversation."""
        return state()

    @app.post("/api/ai/connect")
    def connect(body: Annotated[Any, Body()]):
        """Store the provider, model, address and key in the user's settings folder."""
        b, s = obj(body), need()
        if settings.inside(s.folder):
            raise HTTPException(409, detail=f"the settings folder {settings.folder()} is inside the project; the key "
                                            "is never written there")
        guarded(settings.save, b.get("provider"), b.get("model"), b.get("base_url"), b.get("key"))
        return state()

    @app.post("/api/ai/disconnect")
    def disconnect():
        """Delete the settings file (the key with it) and end the session's grants and the conversation."""
        s = need()
        guarded(s.idle)
        settings.forget()
        s.grants.end_session()
        s.clear()
        return state()

    @app.post("/api/ai/notice")
    def notice():
        """The researcher has read the notice for this provider."""
        need()
        settings.acknowledge()
        return state()

    @app.post("/api/ai/models")
    def models():
        """The connected provider's models."""
        s, cfg = need(), settings.load()
        if cfg is None:
            raise HTTPException(409, detail="no AI is connected; connect one first")
        try:
            return {"models": providers.make(cfg, s.transport).models()}
        except providers.ProviderError as e:
            raise HTTPException(502, detail=str(e)) from None

    @app.post("/api/ai/message")
    def message(body: Annotated[Any, Body()]):
        """The researcher's message; the model answers in the background."""
        s = need()
        guarded(s.send, obj(body).get("text"), False)
        return state(202)

    @app.post("/api/ai/answer")
    def answer(body: Annotated[Any, Body()]):
        """The researcher's answer to the pending request."""
        s = need()
        choice = obj(body).get("choice")
        if choice not in ("refuse", *gr.SCOPES):
            raise HTTPException(422, detail="choice is refuse, once, session or always")
        guarded(s.answer, choice, False)
        return state(202)

    @app.post("/api/ai/resume")
    def resume_turn():
        """Ask again the model turn a limit stopped (PLAN_1_0 RESUME)."""
        guarded(need().resume, False)
        return state(202)

    @app.post("/api/ai/stop")
    def stop_wait():
        """Stop waiting out a limit; the turn waits for Resume."""
        need().stop_wait()
        return state()

    @app.post("/api/ai/revoke")
    def revoke(body: Annotated[Any, Body()]):
        """Switch a grant off."""
        b, s = obj(body), need()
        if b.get("kind") not in gr.KINDS:
            raise HTTPException(422, detail="kind is a number from 1 to 9")
        s.grants.revoke(b["kind"], b.get("dataset"))
        return state()

    @app.post("/api/ai/clear")
    def clear():
        """Start the conversation again."""
        s = need()
        guarded(s.idle)
        s.clear()
        return state()
