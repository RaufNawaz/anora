"""The wheel's build hook (pyproject's [tool.hatch.build.targets.wheel.hooks.custom]): a release wheel carries the
built map, web/dist, as anora/web (served by anora.server.app before a checkout's web/dist), and the built manual,
manual/site, as anora/manual (served at /manual/ by anora.server.manual). An editable install
(`uv sync`, `pip install -e .`) needs neither and is built without them."""
from pathlib import Path

from hatchling.builders.hooks.plugin.interface import BuildHookInterface


class CustomBuildHook(BuildHookInterface):
    def initialize(self, version, build_data):
        if self.target_name != "wheel" or version != "standard":
            return
        dist = Path(self.root) / "web" / "dist"
        if not (dist / "index.html").is_file():
            raise RuntimeError("web/dist is not built, so the wheel would have no map: run `npm ci` and "
                               "`npm run build` in web/ first")
        build_data["force_include"][str(dist)] = "anora/web"
        manual = Path(self.root) / "manual" / "site"     # the manual (anora.server.manual serves it at /manual/)
        if not (manual / "index.html").is_file():
            raise RuntimeError("manual/site is not built, so the wheel would have no manual: run "
                               "`uv run --only-group docs mkdocs build --strict -f manual/mkdocs.yml` first")
        build_data["force_include"][str(manual)] = "anora/manual"
