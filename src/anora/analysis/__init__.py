"""Conjectures on a project's own data: the statistics Context built from a project, and the log.

    ctx = project_context_for(project_dir)              # or project_context(frame_dir, layers, codebook)
    entry = run_and_log(project_dir, ctx, spec)         # valid_spec, run_spec, append to the log
    log_bh(project_dir)                                 # Benjamini-Hochberg across the whole log
"""
# Loaded when first asked for (PEP 562), so a light module of the package (registry, which `anora check`'s parser
# reads on every command) does not pull in scipy through the log.
_FROM = {"load_layers": "context", "project_context": "context", "project_context_for": "context",
         "resolve_level_keys": "context", "slug": "context", "append": "log", "data_id": "log", "entry_of": "log",
         "log_bh": "log", "read_log": "log", "run_and_log": "log", "set_hidden": "log"}


def __getattr__(name: str):
    """A name of __all__ from its module, or a submodule not yet imported (as the eager imports made them)."""
    import importlib
    if name in _FROM:
        return getattr(importlib.import_module(f"{__name__}.{_FROM[name]}"), name)
    try:
        return importlib.import_module(f"{__name__}.{name}")
    except ModuleNotFoundError:
        raise AttributeError(f"module {__name__!r} has no attribute {name!r}") from None


__all__ = [
    "append", "data_id", "entry_of", "load_layers", "log_bh", "project_context", "project_context_for",
    "read_log", "resolve_level_keys", "run_and_log", "set_hidden", "slug",
]
