"""The optional AI (docs/SPEC_WORKBENCH.md, section 7 D): off by default, the researcher's own key, and nothing
sent to a provider without the researcher's grant for that kind of access.

    settings.py   the provider, model and key, in the user's settings folder (never in a project)
    providers.py  two adapters over httpx: Anthropic's Messages API and the OpenAI-compatible chat format
    tools.py      what the AI may ask for: each tool one Project method (anora.api), one of nine kinds
    grants.py     once / for this session / always for this project, within each kind's limit
    record.py     analyses/ai.jsonl: each tool call, its arguments and whether it was granted
    loop.py       the conversation: the model asks, the server waits for a grant, runs the tool, sends the result

The routes are in anora.server.ai_routes; the panel is web/src/Ai.tsx.
"""
