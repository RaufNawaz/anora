"""Anora: a local-first GIS research workbench. See PLAN.md and docs/.

`anora.open(folder)` and `anora.new(folder, country)` are the scripting API (anora.api, docs/API.md),
imported on first use so that `import anora` stays fast and loads no data library.
"""

__version__ = "0.1.0-dev"


def __getattr__(name):
    """anora.open and anora.new, imported from anora.api on first use; AttributeError for any other name."""
    if name in ("open", "new"):
        from anora.api import new_project, open_project
        return open_project if name == "open" else new_project
    raise AttributeError(f"module 'anora' has no attribute {name!r}")
