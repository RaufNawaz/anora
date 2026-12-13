"""The owner's rule: results are never worded causally. Every file written for the conjecture screens
and endpoints is searched for causal words ("fixed effects" is the estimator's name, not a claim)."""
import inspect
import re
from pathlib import Path

from anora import cli
from anora.analysis import jobs
from anora.server.app import add_analysis_routes

ROOT = Path(__file__).resolve().parents[2]
WEB = [ROOT / "web" / "src" / f for f in ("Conjecture.tsx", "ResultCard.tsx", "Explore.tsx", "Plan.tsx",
                                         "Log.tsx", "conjecture.css")] + sorted((ROOT / "web" / "src" / "results").glob("*.tsx"))
CAUSAL = re.compile(r"\b(effects?|impacts?|leads? to|led to|drives?|driven|driving|causes?|caused|causal|affects?|affected)\b",
                    re.IGNORECASE)
NAME = re.compile(r"fixed[ -]effects?", re.IGNORECASE)


def _hits(text: str) -> list[str]:
    return [f"line {i}: {line.strip()}" for i, line in enumerate(text.splitlines(), 1)
            if CAUSAL.search(NAME.sub("", line))]


def test_no_causal_words_in_the_conjecture_files():
    texts = {p.name: p.read_text(encoding="utf-8") for p in WEB}
    texts["jobs.py"] = Path(jobs.__file__).read_text(encoding="utf-8")
    for mod in ("analysis/power.py", "stats/sensitivity.py", "stats/diagnostics.py", "stats/wildboot.py",
                *(f"analysis/more/{p.name}" for p in (ROOT / "src" / "anora" / "analysis" / "more").glob("*.py"))):
        texts[mod] = (ROOT / "src" / "anora" / mod).read_text(encoding="utf-8")
    texts["app.py add_analysis_routes"] = inspect.getsource(add_analysis_routes)
    texts["cli.py cmd_run"] = inspect.getsource(cli.cmd_run)
    found = {k: h for k, t in texts.items() if (h := _hits(t))}
    assert not found, found


def test_the_check_catches_them():
    assert _hits("x has an effect on y") and _hits("this drives that") and _hits("leads to more")
    assert not _hits("district fixed effects") and not _hits("because it is associated with")
