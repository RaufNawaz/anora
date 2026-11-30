"""The local server: a built frame as JSON for the map in `web/`."""
from .app import create_app, serve

__all__ = ["create_app", "serve"]
