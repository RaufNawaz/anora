"""Puts the built front end (web/dist) into the wheel as anora/web and into the sdist as web/dist, so
`pip install anora` serves the map without Node. Build it first: `npm ci && npm run build` in web/.

Without web/dist the package still builds (the server then shows a page saying how to get the map),
unless ANORA_REQUIRE_WEB=1, which the release workflow sets so a release never ships without it."""
from __future__ import annotations

import os
from pathlib import Path

from hatchling.builders.hooks.plugin.interface import BuildHookInterface


class WebDistHook(BuildHookInterface):
    PLUGIN_NAME = "web-dist"

    def initialize(self, version, build_data):
        dist = Path(self.root) / "web" / "dist"
        if not (dist / "index.html").is_file():
            if os.environ.get("ANORA_REQUIRE_WEB") == "1":
                raise RuntimeError("web/dist/index.html is missing: run `npm ci && npm run build` in web/ first")
            self.app.display_warning("web/dist is not built: this package will not serve the map")
            return
        target = "anora/web" if self.target_name == "wheel" else "web/dist"
        build_data["force_include"][str(dist)] = target
