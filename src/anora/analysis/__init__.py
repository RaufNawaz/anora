"""Conjectures on a project's own data: the statistics Context built from a project, and the log.

    ctx = project_context_for(project_dir)              # or project_context(frame_dir, layers, codebook)
    entry = run_and_log(project_dir, ctx, spec)         # valid_spec, run_spec, append to the log
    log_bh(project_dir)                                 # Benjamini-Hochberg across the whole log
"""
from anora.analysis.context import (
    load_layers,
    project_context,
    project_context_for,
    resolve_level_keys,
    slug,
)
from anora.analysis.log import append, data_id, entry_of, log_bh, read_log, run_and_log, set_hidden

__all__ = [
    "append", "data_id", "entry_of", "load_layers", "log_bh", "project_context", "project_context_for",
    "read_log", "resolve_level_keys", "run_and_log", "set_hidden", "slug",
]
