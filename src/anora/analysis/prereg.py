"""Pre-registration (docs/VISION.md, phase 6): analyses/plan.toml, sealed into the analysis log's hash chain.

    title = "Shrines and welfare"                  the plan's fields; known: what the researcher already
    authors = "R. Nawaz"                           knows about the data (OSF's secondary-data template asks)
    known = "We have mapped the shrine counts; we have not looked at welfare."
    blind = false                                  true: the server withholds the planned outcomes' values
    bh_families = ["planned", "all"]               until the seal (both families are always reported)

    [[test]]                                       one per planned test
    id = "p1"
    statement = "More shrines go with higher welfare."
    cuts = [50, 100, 200, 500]                     the Conley cutoffs (km) at the unit, as the run will use
    [test.spec]                                    the specification as the conjecture form builds it,
    unit = "district"                              without statement and without null fields
    y = {key = "welfare", tf = "none"}
    x = [{key = "n_shrines", sign = "+", tf = "log1p"}]
    ...

While unsealed the plan is a draft (add, edit, remove). seal() rewrites plan.toml in its canonical form and
appends a "plan-sealed" event to analyses/log.jsonl holding the plan's SHA-256, the plan itself, the datasets
loaded (each recipe's hash), the tests already in the log and whether blinding was on. After that the plan
changes only by amend(), a "plan-amended" event with the previous hash and what changed; an edit of the file
by hand shows as a hash that no longer matches. Every test logged after the seal is labelled against the plan
sealed at that moment: "planned" (its specification hash and Conley cutoffs equal a planned test's),
"deviation" (same outcome and explanatory variables as a planned test, other fields differ: listed) or
"exploratory"; tests before the seal are "pre-seal". Benjamini-Hochberg is computed within the planned
family and across the whole log (anora.stats.run.bh), and both are always reported.

Anora sees what happened inside the project. It cannot see what was looked at elsewhere, so it cannot prove
the data were unseen; the report says so (SEES, CANNOT).
"""
from __future__ import annotations

import hashlib
import json
import re
import threading
import tomllib
from pathlib import Path

from anora import project as proj
from anora.analysis.log import LOG, _is_v2, _raw, aliases, along, append_event, read_log, run_and_log
from anora.stats.run import bh, valid_spec

PLAN = Path("analyses") / "plan.toml"
# The fields of a specification that change an estimate (the conjecture form's, statement apart).
FIELDS = ("unit", "model", "se", "fe", "exposure", "weights", "k", "perms", "mperms", "seed", "places",
          "composite", "y", "x", "c")
# Fields a run takes as null when absent; full_spec puts them back, since plan.toml cannot hold null.
NULLABLE = ("fe", "exposure", "places", "composite")
FAMILIES = ["planned", "all"]
SEALS = ("plan-sealed", "plan-amended")
STATUSES = ("planned", "deviation", "exploratory", "pre-seal")
# A planned test id: 1-40 characters, safe in TOML, a URL and a file name.
_ID = re.compile(r"[A-Za-z0-9][A-Za-z0-9_-]{0,39}")
_BARE = re.compile(r"[A-Za-z0-9_-]+")
SEES = ("What Anora can see: when the plan was sealed (by this machine's clock) and by whom; which datasets were "
        "loaded then, each pinned by its recipe's hash; how many tests were already in the log and how many of "
        "them used a planned outcome; every test run since, and how each compares with the plan.")
CANNOT = ("What Anora cannot prove: that the data were unseen. It cannot know what was looked at outside Anora "
          "(in other software, in earlier work, in published tables), that this machine's clock was right, or, "
          "until the seal's hash is recorded outside this machine (a commit, an e-mail, the registry), that the "
          "log was not rewritten from the start.")


class PlanError(proj.ProjectError):
    """The plan cannot be read, changed or sealed as asked (the message says why)."""


class PlanState(PlanError):
    """Asked of a plan in the wrong state: sealed when a draft is needed, unsealed, or edited by hand."""


class NoPlan(PlanError):
    """There is no analyses/plan.toml."""


class PlanConflict(PlanState):
    """plan.toml is no longer the version the writer read (another tab, Add to plan or the CLI changed it)."""


# A check of the base and the write it guards, as one step for this process (the server's threads).
_WRITING = threading.Lock()
UNCHECKED = object()     # seal and amend called with no base (the CLI's): plan.toml as it is then


# ---- plan.toml ------------------------------------------------------------------------------------

def _tv(v) -> str:
    """A TOML value (the plan holds only these types)."""
    if isinstance(v, bool):
        return "true" if v else "false"
    if isinstance(v, (int, float)):
        return repr(v)
    if isinstance(v, str):
        return json.dumps(v, ensure_ascii=False).replace("\x7f", "\\u007f")   # JSON escapes are TOML's
    if isinstance(v, list):
        return "[" + ", ".join(_tv(x) for x in v) + "]"
    if isinstance(v, dict):
        return "{" + ", ".join(f"{_tk(k)} = {_tv(x)}" for k, x in sorted(v.items()) if x is not None) + "}"
    raise PlanError(f"plan.toml cannot hold {v!r}")


def _tk(k) -> str:
    """A TOML key: bare when it can be, else quoted."""
    return k if _BARE.fullmatch(str(k)) else json.dumps(str(k), ensure_ascii=False)


def _order(t: dict):
    """p2 before p10."""
    return [int(s) if s.isdigit() else s for s in re.split(r"(\d+)", t["id"] or "")]


def to_toml(plan: dict) -> str:
    """plan.toml's text in canonical form: the fields, then the tests in id order with sorted keys."""
    L = ["# Anora pre-registration plan (docs/VISION.md, phase 6). Draft it with `anora plan add/remove`; once",
         "# `anora plan seal` has run, it changes only by `anora plan amend`, which records the change in the log.", ""]
    L += [f"{k} = {_tv(plan[k])}" for k in ("title", "authors", "known", "blind", "bh_families")]
    for t in sorted(plan["tests"], key=_order):
        L += ["", "[[test]]", f"id = {_tv(t['id'])}", f"statement = {_tv(t['statement'])}"]
        if t.get("cuts") is not None:
            L.append(f"cuts = {_tv(t['cuts'])}")
        L += ["", "[test.spec]", *[f"{k} = {_tv(v)}" for k, v in sorted(t["spec"].items())]]
    return "\n".join(L) + "\n"


def _normal(d) -> dict:
    """The plan as Anora keeps it, from plan.toml's or the API's form; PlanError for a malformed one."""
    if not isinstance(d, dict):
        raise PlanError("a plan is an object (a TOML table)")
    out = {"title": d.get("title") or "", "authors": d.get("authors") or "", "known": d.get("known") or "",
           "blind": d.get("blind", False), "bh_families": d.get("bh_families", FAMILIES)}
    for k in ("title", "authors", "known"):
        if not isinstance(out[k], str):
            raise PlanError(f"{k} must be text")
    if not isinstance(out["blind"], bool):
        raise PlanError("blind must be true or false")
    if not isinstance(out["bh_families"], list) or sorted(map(str, out["bh_families"])) != sorted(FAMILIES):
        raise PlanError('bh_families is ["planned", "all"]: Benjamini-Hochberg is always reported for both')
    out["bh_families"] = list(FAMILIES)  # stored in one order whatever order was given, so the hash is stable
    tests = d.get("test", d.get("tests", []))  # plan.toml's [[test]] or the API's "tests"
    if not isinstance(tests, list):
        raise PlanError("the planned tests must be a list ([[test]] tables)")
    out["tests"], seen = [], set()
    for i, t in enumerate(tests, start=1):
        if not isinstance(t, dict) or not isinstance(t.get("spec"), dict):
            raise PlanError(f"planned test {i} needs a spec table")
        s = t["spec"]
        st = t.get("statement") if t.get("statement") is not None else s.get("statement")
        tid = t.get("id")
        if tid is not None and not (isinstance(tid, str) and _ID.fullmatch(tid)):
            raise PlanError(f"planned test {i}: id {tid!r} must be 1-40 letters, digits, - or _")
        if tid is not None and tid in seen:     # new tests have none yet: _complete numbers them
            raise PlanError(f"two planned tests are called {tid}")
        seen.add(tid)
        cuts = t.get("cuts")
        if cuts is not None and not (isinstance(cuts, list) and all(isinstance(c, (int, float)) and
                                                                    not isinstance(c, bool) for c in cuts)):
            raise PlanError(f"planned test {tid or i}: cuts must be a list of distances in km")
        out["tests"].append({"id": tid, "statement": st if isinstance(st, str) else "", "cuts": cuts,
                             "spec": _clean({k: s.get(k) for k in FIELDS})})
    return out


def read_plan(project_dir) -> dict | None:
    """analyses/plan.toml as a plan, None when there is none; PlanError when it cannot be read."""
    return read_plan_and_sha256(project_dir)[0]


def read_plan_and_sha256(project_dir) -> tuple[dict | None, str | None]:
    """The plan and the SHA-256 of the bytes it was parsed from, from one read (GET /api/plan's pair: a write between
    two reads would pair the old plan with the new file's hash, and a save from that base would pass)."""
    path = Path(project_dir) / PLAN
    if not path.is_file():
        return None, None
    data = path.read_bytes()
    try:
        return _normal(tomllib.loads(data.decode("utf-8"))), hashlib.sha256(data).hexdigest()
    except tomllib.TOMLDecodeError as e:
        raise PlanError(f"{PLAN.as_posix()} is not valid TOML: {e}") from None


def file_sha256(project_dir) -> str | None:
    """The SHA-256 of plan.toml's bytes, None when there is none: the base a writer read (GET /api/plan)."""
    path = Path(project_dir) / PLAN
    return hashlib.sha256(path.read_bytes()).hexdigest() if path.is_file() else None


def _same_base(project_dir, base_sha256: str | None) -> None:
    """PlanConflict unless plan.toml is still the version read as base_sha256 (None: there was none)."""
    if file_sha256(project_dir) != base_sha256:
        raise PlanConflict(f"the plan changed since it was read ({PLAN.as_posix()}: another tab, Add to plan or "
                           "`anora plan` wrote it); read it again and make the change there")


def _write(project_dir, plan: dict) -> Path:
    """Write plan.toml from the plan."""
    return proj.write_text(Path(project_dir) / PLAN, to_toml(plan))


def _clean(v):
    """Null fields dropped at every depth: TOML has no null, and absent and null mean the same in a spec."""
    if isinstance(v, dict):
        return {k: _clean(x) for k, x in v.items() if x is not None}
    return [_clean(x) for x in v] if isinstance(v, list) else v


def _canon(obj) -> str:
    """Canonical JSON (sorted keys, compact), as the log's lines are written: the text that is hashed."""
    return json.dumps(obj, ensure_ascii=False, sort_keys=True, separators=(",", ":"), allow_nan=False)


def canonical(plan: dict) -> dict:
    """The plan as hashed: tests in id order (key order is sorted by _canon)."""
    return {**plan, "tests": sorted(plan["tests"], key=_order)}


def plan_sha256(plan: dict) -> str:
    """The plan's hash: of its content, so reformatting plan.toml or a comment does not change it."""
    return hashlib.sha256(_canon(canonical(plan)).encode("utf-8")).hexdigest()


def full_spec(t: dict) -> dict:
    """A planned test's specification as run_and_log takes it."""
    return {**dict.fromkeys(NULLABLE), **t["spec"], "statement": t["statement"]}


def spec_hash(spec: dict) -> str:
    """The canonical hash of what a specification estimates (its statement and null fields left out)."""
    return hashlib.sha256(_canon(_clean({k: spec.get(k) for k in FIELDS})).encode("utf-8")).hexdigest()


def outcomes(plan: dict) -> set[str]:
    """The planned outcomes' variable keys (a composite outcome's components)."""
    out = set()
    for t in plan["tests"]:
        y = (t["spec"].get("y") or {}).get("key")
        out.update(t["spec"].get("composite") or [] if y == "composite" else [y] if y else [])
    return out


# ---- drafting -------------------------------------------------------------------------------------

def _events(project_dir) -> list[dict]:
    """The seal and amendment lines of the log, oldest first; a v1 log holds none."""
    raw = _raw(Path(project_dir) / LOG)
    return [o for o in raw if o.get("type") == "event" and o.get("event") in SEALS] if _is_v2(raw) else []


def _unsealed(project_dir) -> None:
    """PlanState unless the plan is still a draft."""
    if _events(project_dir):
        raise PlanState("the plan is sealed: it changes only by `anora plan amend --reason ...` (POST /api/plan/amend), "
                        "which records the change in the analysis log")


def _complete(ctx, plan: dict, used=()) -> dict:
    """Ids for new tests, each test's Conley cutoffs from the project, and every test checked (valid_spec, a
    statement, no two alike). ctx None skips the data checks. used: ids of earlier sealed plans, never reissued."""
    ids = [t["id"] for t in plan["tests"]] + list(used)
    # New ids continue after the highest pN, counting earlier sealed plans, so a label never names two tests.
    n = max((int(i[1:]) for i in ids if i and re.fullmatch(r"p\d+", i)), default=0)
    seen: dict[str, str] = {}
    for t in plan["tests"]:
        if t["id"] is None:
            n += 1
            t["id"] = f"p{n}"
        if not t["statement"].strip():
            raise PlanError(f"planned test {t['id']}: write the conjecture in words first")
        if ctx is not None:
            msg = valid_spec(ctx, full_spec(t))
            if msg is not None:
                raise PlanError(f"planned test {t['id']}: {msg}")
            # Recorded with the test: a later run with other cutoffs is then a deviation, not planned.
            t["cuts"] = ctx.cuts_for(t["spec"]["unit"])
        h = spec_hash(t["spec"])
        if h in seen:
            raise PlanError(f"planned tests {seen[h]} and {t['id']} are the same specification")
        seen[h] = t["id"]
    return plan


def draft(project_dir, title=None, authors=None, known=None, blind=None) -> dict:
    """Create the plan, or change its fields while it is unsealed (None leaves a field as it is)."""
    _unsealed(project_dir)
    plan = read_plan(project_dir) or _normal({})
    for k, v in (("title", title), ("authors", authors), ("known", known), ("blind", blind)):
        if v is not None:
            plan[k] = v
    plan = _normal(plan)
    _write(project_dir, plan)
    return plan


def add_test(project_dir, ctx, spec: dict, statement: str | None = None, id_: str | None = None) -> dict:
    """Add one planned test (spec as the conjecture form builds it), checked with valid_spec; returns it."""
    _unsealed(project_dir)
    plan = read_plan(project_dir) or _normal({})
    if not isinstance(spec, dict):
        raise PlanError("not a conjecture spec")
    if id_ is not None and any(t["id"] == id_ for t in plan["tests"]):
        raise PlanError(f"there is already a planned test {id_}")
    new = _normal({"test": [{"id": id_, "statement": statement, "spec": spec}]})["tests"][0]
    plan["tests"].append(new)
    _write(project_dir, _complete(ctx, plan))
    return new


def remove_test(project_dir, id_: str) -> dict:
    """Drop one planned test from the draft; returns the plan."""
    _unsealed(project_dir)
    plan = read_plan(project_dir)
    if plan is None or not any(t["id"] == id_ for t in plan["tests"]):
        raise PlanError(f"no planned test {id_}")
    plan["tests"] = [t for t in plan["tests"] if t["id"] != id_]
    _write(project_dir, plan)
    return plan


def replace_plan(project_dir, ctx, body, base_sha256: str | None) -> tuple[dict, str]:
    """The whole plan at once (PUT /api/plan), while unsealed, only over the version read: base_sha256 is the
    file_sha256 the writer read (None: it saw no plan); PlanConflict, nothing written, when plan.toml differs now.
    Returns the plan and the SHA-256 of the bytes written (the next base), not of plan.toml once the lock is let go."""
    _unsealed(project_dir)
    _same_base(project_dir, base_sha256)
    plan = _complete(ctx, _normal(body))
    with _WRITING:
        _unsealed(project_dir)
        _same_base(project_dir, base_sha256)
        _write(project_dir, plan)
    return plan, hashlib.sha256(to_toml(plan).encode("utf-8")).hexdigest()   # _write's bytes: UTF-8, LF


# ---- sealing --------------------------------------------------------------------------------------

def datasets_loaded(project_dir) -> list[dict]:
    """Every dataset's recipe by key with its SHA-256 (line endings normalised, as data ids are)."""
    d = Path(project_dir) / "recipes"
    return [{"key": r.stem, "recipe_sha256": hashlib.sha256(r.read_bytes().replace(b"\r\n", b"\n")).hexdigest()}
            for r in sorted(d.glob("*.toml"))] if d.is_dir() else []


def _tests_before(log: list[dict], plan: dict) -> dict:
    """What the log already held at the seal: how much of the planned question had been looked at."""
    outs, hs = outcomes(plan), {spec_hash(t["spec"]) for t in plan["tests"]}
    return {"count": len(log), "ids": [e["id"] for e in log],
            "with_planned_outcome": sum(1 for e in log if e["spec"]["y"].get("key") in outs),
            "identical_to_planned": sum(1 for e in log if spec_hash(e["spec"]) in hs)}


def _event(project_dir, plan: dict) -> dict:
    """The fields a seal and an amendment share: the plan, its hash, the datasets and blinding."""
    return {"plan_sha256": plan_sha256(plan), "n_planned": len(plan["tests"]),
            "datasets_loaded": datasets_loaded(project_dir),
            "blinding": {"on": plan["blind"], "outcomes": sorted(outcomes(plan))}, "plan": canonical(plan)}


def seal(project_dir, ctx=None, base_sha256=UNCHECKED) -> dict:
    """Seal the plan: canonical plan.toml, and a "plan-sealed" event in the log. Returns the event line. With
    base_sha256 (the file_sha256 the sealer read), PlanConflict when plan.toml differs from it: what is sealed
    is what was seen."""
    with _WRITING:
        _unsealed(project_dir)
        if base_sha256 is not UNCHECKED:
            _same_base(project_dir, base_sha256)
        plan = read_plan(project_dir)
        if plan is None or not plan["tests"]:
            raise PlanError("there is nothing to seal: add a planned test first (`anora plan add`)")
        plan = _complete(ctx, plan)
        _write(project_dir, canonical(plan))
        log = read_log(project_dir)
        return append_event(project_dir, {"event": "plan-sealed", **_event(project_dir, plan),
                                          "tests_before_seal": _tests_before(log, plan)})


def _diff(old: dict, new: dict) -> dict:
    """What an amendment changes: plan fields, tests added and removed, and each kept test's changed fields."""
    fields = [{"field": k, "was": old.get(k), "now": new.get(k)} for k in ("title", "authors", "known", "blind")
              if old.get(k) != new.get(k)]
    o, n = {t["id"]: t for t in old["tests"]}, {t["id"]: t for t in new["tests"]}
    changed = []
    for i in sorted(set(o) & set(n)):
        a, b = {**o[i]["spec"], "statement": o[i]["statement"], "cuts": o[i].get("cuts")}, \
               {**n[i]["spec"], "statement": n[i]["statement"], "cuts": n[i].get("cuts")}
        diff = [{"field": k, "was": a.get(k), "now": b.get(k)} for k in sorted(set(a) | set(b)) if a.get(k) != b.get(k)]
        if diff:
            changed.append({"id": i, "fields": diff})
    return {"fields": fields, "added": sorted(set(n) - set(o)), "removed": sorted(set(o) - set(n)), "changed": changed}


def amend(project_dir, reason: str, ctx=None, plan=None, base_sha256=UNCHECKED) -> dict:
    """Record a change to a sealed plan: plan (the API's), or plan.toml as edited on disk. A "plan-amended"
    event with the previous hash, the reason and what changed. Returns the event line. With base_sha256 (the
    file_sha256 the writer read), PlanConflict when plan.toml differs from it, nothing written."""
    ev = _events(project_dir)
    if not ev:
        raise PlanState("the plan is not sealed: edit it freely, then `anora plan seal`")
    if not isinstance(reason, str) or not reason.strip():
        raise PlanError("say why the plan changes (--reason): it is kept in the log with the change")
    new = _complete(ctx, _normal(plan) if plan is not None else read_plan(project_dir) or _normal({}),
                    used=[t["id"] for e in ev for t in e["plan"]["tests"]])
    if not new["tests"]:
        raise PlanError("an amended plan still needs a planned test")
    old = ev[-1]["plan"]
    if plan_sha256(new) == ev[-1]["plan_sha256"]:
        raise PlanState("the plan is as sealed: there is nothing to amend")
    with _WRITING:
        if base_sha256 is not UNCHECKED:
            _same_base(project_dir, base_sha256)
        if _events(project_dir)[-1]["hash"] != ev[-1]["hash"]:
            raise PlanConflict("the plan was amended while this amendment was made; read it again")
        _write(project_dir, canonical(new))
        log = read_log(project_dir)
        since = log[_tests_logged_before(project_dir, ev[-1]["hash"]):]  # the tests run under the plan replaced
        return append_event(project_dir, {"event": "plan-amended", **_event(project_dir, new),
                                          "previous_sha256": ev[-1]["plan_sha256"], "reason": reason.strip(),
                                          "changes": _diff(old, new),
                                          "tests_since_last_seal": {"count": len(since), "ids": [x["id"] for x in since]}})


def _tests_logged_before(project_dir, line_hash: str) -> int:
    """How many tests the log holds before the line with hash line_hash (all of them if it is absent)."""
    n = 0
    for o in _raw(Path(project_dir) / LOG):
        if o.get("hash") == line_hash:
            return n
        n += o.get("type") == "test"
    return n


def state(project_dir) -> dict:
    """{exists, sealed, sha256 (of plan.toml now), sealed_sha256, modified (plan.toml no longer matches the
    last seal or amendment), sealed_at, seal_hash (the seal's log line: the anchor to record elsewhere),
    amendments, blinded (the outcomes withheld now)}."""
    plan = read_plan(project_dir)
    ev = _events(project_dir)
    now = None if plan is None else plan_sha256(plan)
    blinded = set(outcomes(plan)) if plan and plan["blind"] and not ev else set()
    if blinded:     # with each variable made by a code file whose text names one (anora.workbench.variables)
        from anora.workbench.variables import blinded_with_code
        blinded = blinded_with_code(project_dir, blinded)
    return {"exists": plan is not None, "sealed": bool(ev), "sha256": now,
            "sealed_sha256": ev[-1]["plan_sha256"] if ev else None,
            "modified": bool(ev) and now != ev[-1]["plan_sha256"],
            "sealed_at": ev[0]["ts"] if ev else None, "sealed_by": ev[0]["by"] if ev else None,
            "seal_hash": ev[0]["hash"] if ev else None, "amendments": max(len(ev) - 1, 0),
            # Blinding ends at the seal: from then on every look at the data is labelled against the plan.
            "blinded": sorted(blinded)}


def seal_events(project_dir) -> list[dict]:
    """The seal and each amendment, as logged."""
    return _events(project_dir)


# ---- labels and families --------------------------------------------------------------------------

def _same_question(t: dict, s: dict) -> bool:
    """Same outcome and same set of explanatory variables: a run of t's question, whatever else differs."""
    ts = t["spec"]
    return ((ts.get("y") or {}).get("key") == (s.get("y") or {}).get("key")
            and sorted(v.get("key") for v in ts.get("x") or []) == sorted(v.get("key") for v in s.get("x") or []))


def differs(t: dict, entry: dict) -> list[dict]:
    """The fields in which a logged test differs from planned test t: [{field, planned, run}]."""
    s = entry["spec"]
    out = [{"field": k, "planned": t["spec"].get(k), "run": s.get(k)} for k in FIELDS
           if _clean(t["spec"].get(k)) != _clean(s.get(k))]
    # Cutoffs are compared only when both sides recorded them.
    if t.get("cuts") is not None and entry.get("cuts") is not None and list(t["cuts"]) != list(entry["cuts"]):
        out.append({"field": "cuts", "planned": t["cuts"], "run": entry["cuts"]})
    return out


def classify(entry: dict, plan: dict | None) -> dict:
    """{status, plan_id, differs} of one logged test against the plan in force when it was logged."""
    if plan is None:
        return {"status": "pre-seal", "plan_id": None, "differs": []}
    h, best = spec_hash(entry["spec"]), None
    for t in plan["tests"]:
        d = differs(t, entry)
        if not d and spec_hash(t["spec"]) == h:
            return {"status": "planned", "plan_id": t["id"], "differs": []}
        # A deviation is told against the planned test it differs from least.
        if _same_question(t, entry["spec"]) and (best is None or len(d) < len(best[1])):
            best = (t, d)
    if best is None:
        return {"status": "exploratory", "plan_id": None, "differs": []}
    return {"status": "deviation", "plan_id": best[0]["id"], "differs": best[1]}


def _key(id_) -> str:
    """A test id as a dict key that keeps its type."""
    return json.dumps(id_)          # 1 and "1" are different ids


def labels(project_dir) -> dict[str, dict]:
    """Every logged test's label, keyed by json.dumps(id), against the plan in force when it was logged."""
    raw = _raw(Path(project_dir) / LOG)
    raw, alias, out = raw[1:] if _is_v2(raw) else raw, aliases(raw), {}
    # The plan in force along each line's own ancestry: a merged branch's test never sees the other side's seal.
    plans = along(raw, lambda plan, o: o["plan"] if o.get("type") == "event" and o.get("event") in SEALS else plan)
    for o, current in zip(raw, plans, strict=True):
        if o.get("type", "test") == "test" and "format" not in o:  # a v1 line has no type and is a test
            out[_key(alias.get(o.get("hash"), o.get("id")))] = classify(o, current)
    return out


def label_of(labs: dict, e: dict) -> dict:
    """e's label from labels(), pre-seal when it has none."""
    return labs.get(_key(e.get("id")), {"status": "pre-seal", "plan_id": None, "differs": []})


def annotate(project_dir, views: list[dict]) -> list[dict]:
    """Add plan_status (planned, deviation, exploratory or pre-seal) and plan {plan_id, differs} to log views."""
    labs = labels(project_dir)
    for v in views:
        lab = label_of(labs, v)
        v["plan_status"], v["plan"] = lab["status"], {"plan_id": lab["plan_id"], "differs": lab["differs"]}
    return views


def families(project_dir, log: list[dict] | None = None, labs: dict | None = None) -> dict:
    """Benjamini-Hochberg within the planned family (the tests labelled planned) and across the whole log."""
    log = read_log(project_dir) if log is None else log
    labs = labels(project_dir) if labs is None else labs
    return {"planned": bh([e for e in log if label_of(labs, e)["status"] == "planned"]), "all": bh(log)}


# ---- running the plan -----------------------------------------------------------------------------

def sealed_plan(project_dir) -> dict:
    """The plan as last sealed or amended (from the log); PlanError when unsealed or edited by hand since."""
    st = state(project_dir)
    if not st["sealed"]:
        raise PlanState("seal the plan before running it (`anora plan seal`): a run before the seal is not planned")
    if st["modified"]:
        raise PlanState(f"{PLAN.as_posix()} no longer matches the sealed plan (sha256 {st['sealed_sha256']}, now "
                        f"{st['sha256']}): record the change with `anora plan amend --reason ...` or restore the file")
    return _events(project_dir)[-1]["plan"]


def pending(project_dir) -> tuple[list[dict], list[str]]:
    """(planned tests not yet run as planned, ids of those that were)."""
    plan = sealed_plan(project_dir)
    labs = labels(project_dir)
    # Keyed by id and spec hash: a test whose spec an amendment changed is pending again.
    done = {(lab["plan_id"], spec_hash(e["spec"])) for e in read_log(project_dir)
            if (lab := label_of(labs, e))["status"] == "planned" and not e.get("error")}
    todo = [t for t in plan["tests"] if (t["id"], spec_hash(t["spec"])) not in done]
    return todo, [t["id"] for t in plan["tests"] if t not in todo]


def run_one(project_dir, ctx, t: dict) -> dict:
    """Run and log one planned test (anora.analysis.log.run_and_log); the entry's ctx names the plan's test."""
    return run_and_log(project_dir, ctx, full_spec(t), info={"plan": t["id"]})


# ---- exports for registries -----------------------------------------------------------------------

def export_json(project_dir) -> str:
    """The plan for a registry, as plain JSON: the plan, its hash, and the seal and amendments as logged."""
    plan = read_plan(project_dir)
    if plan is None:
        raise NoPlan(f"no plan: {PLAN.as_posix()} does not exist (`anora plan new`)")
    # Each event's plan is the body's plan or an earlier one; its hash and line hash stay for checking.
    ev = [{k: v for k, v in e.items() if k not in ("plan", "type", "prev")} for e in _events(project_dir)]
    body = {"format": "anora-plan", "v": 1, "plan_sha256": plan_sha256(plan), "state": state(project_dir),
            "plan": canonical(plan), "events": ev, "can_see": SEES, "cannot_prove": CANNOT}
    return json.dumps(body, ensure_ascii=False, indent=1) + "\n"


def _var(v: dict) -> str:
    """A variable as text: its key, wrapped in its transform when it has one."""
    tf = v.get("tf", "none")
    return v.get("key", "?") if tf == "none" else f"{tf}({v.get('key', '?')})"


def spec_text(t: dict) -> str:
    """One planned test's specification in words, from its fields only."""
    s = t["spec"]
    xs = ", ".join(f"{_var(v)} (expected sign {v.get('sign')})" for v in s.get("x") or [])
    cs = ", ".join(_var(v) for v in s.get("c") or []) or "none"
    cuts = ", ".join(f"{c:g}" for c in t.get("cuts") or []) or "not recorded"
    return (f"{'Poisson' if s.get('model') == 'poisson' else 'OLS'} of {_var(s.get('y') or {})} on {xs}; controls "
            f"{cs}; unit {s.get('unit')}; standard errors {s.get('se')}; fixed effects {s.get('fe') or 'none'}"
            + (f"; exposure {s['exposure']}" if s.get("exposure") else "")
            + (f"; composite of {', '.join(s['composite'])}" if s.get("composite") else "")
            + f"; Conley cutoffs {cuts} km; neighbour weights {s.get('weights')} (k = {s.get('k')}); "
              f"{s.get('perms')} permutations, {s.get('mperms')} Moran permutations, seed {s.get('seed')}")


def export_osf(project_dir) -> str:
    """The plan as Markdown in the sections of OSF's preregistration template for secondary data
    (https://osf.io/sjrkv/wiki), to paste into a registry. Anora uploads nothing. A question the project does
    not record is answered "not recorded"."""
    plan = read_plan(project_dir)
    if plan is None:
        raise NoPlan(f"no plan: {PLAN.as_posix()} does not exist (`anora plan new`)")
    st, ev = state(project_dir), _events(project_dir)
    NR = "not recorded"
    recipes = []
    for d in datasets_loaded(project_dir):
        try:
            src = tomllib.loads((Path(project_dir) / "recipes" / f"{d['key']}.toml").read_text(encoding="utf-8"))
        except (OSError, tomllib.TOMLDecodeError):
            src = {}
        s = src.get("source") or {}
        recipes.append(f"- {d['key']}: file {s.get('file') or NR}, SHA-256 {s.get('sha256') or NR}, "
                       f"URL {s.get('url') or NR}, fetched {s.get('fetched') or NR} (recipe SHA-256 {d['recipe_sha256']})")
    tests = plan["tests"]
    var = {"y": set(), "x": set(), "c": set()}
    for t in tests:
        var["y"].add(_var(t["spec"].get("y") or {}))
        var["x"].update(_var(v) for v in t["spec"].get("x") or [])
        var["c"].update(_var(v) for v in t["spec"].get("c") or [])
    before = ev[0].get("tests_before_seal") if ev else None
    moment = (f"Sealed {st['sealed_at']} by {st['sealed_by']}: plan SHA-256 {st['sealed_sha256']}; the seal is line "
              f"{st['seal_hash']} of the project's hash-chained analysis log (`anora log verify --anchor` checks it). "
              + (f"At the seal the log held {before['count']} test(s), {before['with_planned_outcome']} with a planned "
                 f"outcome and {before['identical_to_planned']} identical to a planned test."
                 if before else "")
              if ev else "Not sealed yet: this is a draft.")
    sec = [
        "# Preregistration (secondary data)", "",
        (f"*Written by Anora from analyses/plan.toml (SHA-256 {plan_sha256(plan)}), in the sections of OSF's "
        "template for secondary data (https://osf.io/sjrkv/wiki). Anora uploads nothing: paste this into the "
        "registry yourself.*"), "",
        "## Study information", "",
        "### Title", "", plan["title"] or NR, "",
        "### Authors", "", plan["authors"] or NR, "",
        "### Research questions", "", *[f"- {t['id']}: {t['statement']}" for t in tests], "",
        "### Hypotheses and/or estimates", "",
        *[f"- {t['id']}: " + "; ".join(f"the association of {_var(v)} with {_var(t['spec'].get('y') or {})} is "
                                       + {"+": "positive", "-": "negative", "0": "not predicted (exploratory)"}.get(v.get("sign"), NR)
                                       for v in t["spec"].get("x") or []) for t in tests], "",
        "Results are associations among areal units; none is stated as causal.", "",
        "## Data description", "",
        "### Name or brief description of data set(s)", "", *(recipes or [NR]), "",
        "### Is this data open or publicly available?", "", NR, "",
        "### How can the data be accessed?", "", "See each data set's URL above.", "",
        "### Date of download or access", "", "See each data set's fetched date above.", "",
        "### Data source", "", "See each data set above.", "",
        "### Codebook", "", "Each recipe's [[columns]] (exported as data/codebook.csv in the replication package).", "",
        "### Sampling and data collection procedures", "", NR, "",
        "## Knowledge of data", "",
        "### Prior work based on the dataset", "", NR, "",
        "### Prior research activity", "", NR, "",
        "### Prior knowledge of the current dataset", "", plan["known"] or NR, "",
        "### Moment of preregistration", "", moment, "", SEES, "", CANNOT, "",
        "## Current study: variables", "",
        "### Manipulated variables", "", "None: the data are observational.", "",
        "### Measured variables", "",
        f"- Outcomes: {', '.join(sorted(var['y'])) or NR}",
        f"- Explanatory variables: {', '.join(sorted(var['x'])) or NR}",
        f"- Controls: {', '.join(sorted(var['c'])) or 'none'}", "",
        "### Scales", "", NR, "",
        "### Index/indices", "",
        "; ".join(f"{t['id']}: composite of {', '.join(t['spec']['composite'])}" for t in tests
                  if t["spec"].get("composite")) or "None.", "",
        "### Transformations", "", "As written with each variable above: none, log1p, z, log1p_z, asinh or asinh_z.", "",
        "### Data inclusion/exclusion", "",
        "Every unit at the test's unit level with a value of every variable in the test.", "",
        "### Outliers", "", "None removed.", "",
        "### Weights", "", "Observations are unweighted.", "",
        "### Sample size", "", "Every unit at the planned unit level with complete data; N is reported with each result.", "",
        "### Missing data", "", ("A unit missing a value of any variable in a test is left out of that test; nothing "
                                "is imputed."), "",
        "## Current study: analyses", "",
        "### Statistical models", "", *[f"- {t['id']}: {spec_text(t)}" for t in tests], "",
        "### Follow-up analyses", "", NR, "",
        "### Inference criteria", "",
        ("The headline p of each explanatory variable is the largest of the p from the test's own standard errors, the "
         "Conley p at each cutoff and the spatial-noise placebo p. Benjamini-Hochberg-adjusted p is reported within the "
         "planned family (the tests above, each at its first planned run) and across every test in the analysis log."), "",
        "### Sensitivity analyses", "", NR, "",
        "### Statistical analysis backup plan", "", NR, "",
        "### Exploratory analysis", "",
        ("Every test run after the seal that is not in this plan is labelled in the log: a deviation (a planned "
         "question run with other choices, the differing fields listed) or exploratory."), "",
        "## Other relevant information", "",
        "### Other", "", f"Outcome blinding before the seal: {'on' if plan['blind'] else 'off'}.", "",
    ]
    return "\n".join(sec)
