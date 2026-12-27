#!/usr/bin/env python3
"""Drive the built desktop shell through its own webview (PLAN_1_0 0.3 spike; docs/findings/door_b_spike.md), with
tauri-driver (`cargo install tauri-driver`) and WebKitWebDriver (Debian/Ubuntu: webkit2gtk-driver) on Linux:

    python3 desktop/scripts/drive.py APP_BINARY EMPTY_WORK_FOLDER SCREENSHOT_FOLDER

It starts tauri-driver itself (on port 4444) with WORK/app_cwd as the app's working folder, where WebKitGTK saves a
download when the shell names no folder for it; the sample is written to WORK/sample.

It sees: the shell's start screen loaded in its webview from the sidecar (127.0.0.1, the one-time link redeemed: the
page holds the launch's cookie, so its writes are accepted); Open the sample written into the work folder and opened
at /p/<id>/ with its map drawn; a test logged from the page itself and finished; then what the webview does with the
app's download, clipboard and new-window sites (Export's .zip link, a blob download, navigator.clipboard, the
manual's window.open), reported as found, never as passing. A screenshot at each step. Stdlib only."""
from __future__ import annotations

import base64
import contextlib
import json
import shutil
import subprocess
import sys
import time
import urllib.request
from pathlib import Path

DRIVER = "http://127.0.0.1:4444"
out: list[str] = []
failed = False


def ok(cond: bool, msg: str) -> None:
    global failed
    out.append(f"{'ok  ' if cond else 'FAIL'} {msg}")
    failed |= not cond


def found(msg: str) -> None:
    out.append(f"seen {msg}")


def call(method: str, path: str, body: dict | None = None, timeout: float = 120):
    data = json.dumps(body).encode() if body is not None else None
    req = urllib.request.Request(DRIVER + path, data=data, method=method, headers={"Content-Type": "application/json"})
    with urllib.request.urlopen(req, timeout=timeout) as r:
        return json.loads(r.read() or b"{}").get("value")


class Session:
    def __init__(self, app: str):
        caps = {"capabilities": {"alwaysMatch": {"tauri:options": {"application": app}}}}
        self.id = call("POST", "/session", caps)["sessionId"]

    def s(self, method, path, body=None, timeout=120):
        return call(method, f"/session/{self.id}{path}", body, timeout)

    def url(self) -> str:
        return self.s("GET", "/url")

    def js(self, script: str, *args):
        return self.s("POST", "/execute/sync", {"script": script, "args": list(args)})

    def js_async(self, script: str, *args, timeout=300):
        return self.s("POST", "/execute/async", {"script": script, "args": list(args)}, timeout=timeout)

    def shot(self, path: Path) -> None:
        path.write_bytes(base64.b64decode(self.s("GET", "/screenshot")))

    def wait(self, script: str, seconds: float, *args):
        t = time.monotonic()
        while time.monotonic() - t < seconds:
            with contextlib.suppress(OSError):  # the page is navigating
                v = self.js(script, *args)
                if v:
                    return v
            time.sleep(0.25)
        return None

    def close(self):
        with contextlib.suppress(OSError):
            self.s("DELETE", "")


CLICK_BY_TEXT = """const [sel, text] = arguments; const el = [...document.querySelectorAll(sel)]
  .find((e) => e.textContent.trim() === text); if (el) el.click(); return !!el;"""
SET_VALUE = """const [sel, v] = arguments; const el = document.querySelector(sel); if (!el) return false;
  Object.getOwnPropertyDescriptor(HTMLInputElement.prototype, 'value').set.call(el, v);
  el.dispatchEvent(new Event('input', {bubbles: true})); return true;"""
RUN_TEST = """const done = arguments[arguments.length - 1]; (async () => {
  const get = async (p) => (await fetch(p)).json();
  const vars = await get('api/variables');
  const at = (u) => vars.variables.filter((v) => !v.retired && v.layer && !v.count && v.units.includes(u.key));
  const u = vars.units.find((z) => z.key !== 'hex' && z.level !== null && at(z).length >= 2);
  if (!u) return {state: 'failed', error: 'no unit with two variables'};
  const [y, x] = at(u);
  const spec = {statement: `Units with higher ${x.key} have higher ${y.key} (door B)`, unit: u.key,
    y: {key: y.key, tf: 'none'}, x: [{key: x.key, tf: 'none', sign: '+'}], c: [], model: 'ols', se: 'hc1', fe: null,
    exposure: null, weights: 'contig', k: 6, perms: 99, mperms: 99, seed: 11, places: null, composite: null};
  const r = await fetch('api/conjectures', {method: 'POST', headers: {'Content-Type': 'application/json',
    'X-Anora': '1'}, body: JSON.stringify(spec)});
  if (!r.ok) return {state: 'failed', error: `${r.status} ${await r.text()}`};
  const {job} = await r.json();
  for (let i = 0; i < 400; i++) {
    const j = await get(`api/jobs/${job}`);
    if (j.state === 'done' || j.state === 'failed') return j;
    await new Promise((ok) => setTimeout(ok, 300));
  }
  return {state: 'failed', error: 'not finished'};
})().then(done, (e) => done({state: 'failed', error: String(e)}));"""
SITES = """window.__doorb = {}; const box = document.createElement('div');
  box.style = 'position:fixed;top:0;left:0;z-index:99999;background:#fff';
  const blob = document.createElement('a'); blob.id = 'doorb-blob'; blob.textContent = 'blob';
  blob.href = URL.createObjectURL(new Blob(['a,b\\n1,2\\n'], {type: 'text/csv'})); blob.download = 'door_b.csv';
  const server = document.createElement('a'); server.id = 'doorb-server'; server.textContent = 'server';
  server.href = arguments[0]; server.download = '';
  const clip = document.createElement('button'); clip.id = 'doorb-clip'; clip.textContent = 'clip';
  clip.onclick = () => { if (!navigator.clipboard) { window.__doorb.clip = 'navigator.clipboard is undefined'; return; }
    navigator.clipboard.writeText('anora door B').then(() => { window.__doorb.clip = 'resolved'; },
      (e) => { window.__doorb.clip = 'refused: ' + e; }); };
  const open = document.createElement('button'); open.id = 'doorb-open'; open.textContent = 'open';
  open.onclick = () => { const w = window.open(new URL('manual/', document.baseURI).href, '_blank', 'noopener');
    window.__doorb.open = String(w); };
  const blank = document.createElement('a'); blank.id = 'doorb-blank'; blank.textContent = 'blank';
  blank.href = 'manual/'; blank.target = '_blank'; blank.rel = 'noopener';
  box.append(blob, ' ', server, ' ', clip, ' ', open, ' ', blank); document.body.appendChild(box);"""


def main(app: str, work: Path, shots: Path) -> int:
    cwd = work / "app_cwd"
    cwd.mkdir(parents=True, exist_ok=True)
    shots.mkdir(parents=True, exist_ok=True)
    driver = subprocess.Popen([shutil.which("tauri-driver") or "tauri-driver", "--port", "4444"], cwd=cwd)
    for _ in range(50):
        try:
            call("GET", "/status", timeout=2)
            break
        except OSError:
            time.sleep(0.2)
    t0 = time.monotonic()
    s = Session(app)
    try:
        start = s.wait("return location.host.startsWith('127.0.0.1:') && document.querySelector('.btn') "
                       "&& document.body.innerText.includes('Open the sample') && location.href", 120)
        ok(bool(start), f"the start screen loaded in the webview from the sidecar ({start}; "
                        f"{time.monotonic() - t0:.1f} s from the session's start)")
        ok(start is not None and "once=" not in start, "the one-time code is gone from the address (redeemed)")
        s.shot(shots / "1_start.png")

        ok(s.js(CLICK_BY_TEXT, "button", "Open the sample"), "Open the sample clicked")
        ok(bool(s.wait("return !!document.querySelector('#start-sample')", 10)), "its folder field shown")
        s.js(SET_VALUE, "#start-sample", str(work / "sample"))
        ok(s.js(CLICK_BY_TEXT, "button", "Write the sample"), "Write the sample clicked")
        opened = s.wait("return /\\/p\\/[0-9a-f]{12}\\/$/.test(location.pathname) && location.href", 240)
        ok(bool(opened), f"the sample opened at {opened}")
        drawn = s.wait("return document.querySelector('.stage') && window.__anoraMapIdle && true", 90)
        if drawn:
            idle = s.js_async("const d = arguments[0]; Promise.race([window.__anoraMapIdle(), new Promise((r) => "
                              "setTimeout(() => r('not idle in 30 s'), 30000))]).then((v) => d(String(v)));", timeout=60)
            found(f"the map's idle signal: {idle}; basemap: {s.js('return document.documentElement.dataset.basemap')}")
        ok(bool(drawn), "the sample's map stage is on the page")
        time.sleep(2)
        s.shot(shots / "2_sample.png")

        job = s.js_async(RUN_TEST, timeout=300) or {}
        ok(job.get("state") == "done", f"a test logged from the page and finished: {job.get('state')} "
                                       f"{job.get('error') or ''}".strip())
        s.js("location.reload()")
        time.sleep(1)
        s.wait("return document.querySelector('.stage') && true", 60)
        time.sleep(2)
        s.shot(shots / "3_after_test.png")
        logged = s.js_async("const d = arguments[0]; fetch('api/analyses').then((r) => r.json()).then((v) => "
                            "d((v.entries.find((e) => JSON.stringify(e).includes('(door B)')) || {}).id ?? null), "
                            "(e) => d(null));", timeout=30)
        ok(logged is not None, f"the test is in the project's log (GET api/analyses), as #{logged}")
        el = s.s("POST", "/element", {"using": "css selector", "value": '.rail-item[data-section="test"]'})
        s.s("POST", f"/element/{next(iter(el.values()))}/click", {})
        time.sleep(1)
        el = s.s("POST", "/element", {"using": "xpath", "value": "//button[starts-with(normalize-space(.), 'Log')]"})
        s.s("POST", f"/element/{next(iter(el.values()))}/click", {})
        shown = s.wait("return document.body.innerText.includes(arguments[0]) && arguments[0]", 30, f"#{logged}")
        ok(bool(shown), f"the Test section's Log, opened from the rail, shows #{logged}")
        time.sleep(1)
        s.shot(shots / "4_test_section.png")

        # what the webview does with downloads, the clipboard and new windows, each from a real click (WebDriver's
        # element click, which carries the user's gesture as a person's click does): found, not judged
        before = s.url()
        handles = len(s.s("GET", "/window/handles"))
        s.js(SITES, f"api/analyses/{logged}/code/python?download=1")
        for name in ("doorb-blob", "doorb-server", "doorb-clip", "doorb-open", "doorb-blank"):
            el = s.s("POST", "/element", {"using": "css selector", "value": f"#{name}"})
            s.s("POST", f"/element/{next(iter(el.values()))}/click", {})
            time.sleep(2)
        seen = s.js("return window.__doorb")
        if shutil.which("xclip"):
            got = subprocess.run(["xclip", "-o", "-selection", "clipboard"], capture_output=True, text=True, timeout=10,
                                 check=False)
            seen["clip"] = f"{seen.get('clip')}; the system clipboard holds {got.stdout!r}"
        files = sorted(p.name for p in cwd.iterdir())
        found(f"a blob download (a[download] of an object URL, as Data's CSV and the figures save): "
              f"files in the app's working folder afterwards: {files}; the page stayed at its address: "
              f"{s.url() == before}")
        found("a server download (a[download] of api/analyses/<id>/code/python?download=1, sent as an attachment, "
              "as Export's .zip and the reports): see the files above")
        found(f"navigator.clipboard.writeText from a click: {seen.get('clip')}")
        found(f"window.open of the manual from a click (the command palette's The manual): windows before {handles}, "
              f"after {len(s.s('GET', '/window/handles'))}; window.open returned {seen.get('open')}; the page "
              f"stayed at its address: {s.url() == before}")
        found(f"an a[target=_blank] link to the manual from a click (the Report's and the study home's manual "
              f"links): windows after all clicks {len(s.s('GET', '/window/handles'))}; the page's address after: "
              f"{s.url()}")
        s.shot(shots / "5_after_sites.png")
    finally:
        s.close()
        driver.terminate()
        driver.wait(10)
    print("\n".join(out))
    print(f"{sum(o.startswith('ok') for o in out)} ok, {sum(o.startswith('FAIL') for o in out)} failed, "
          f"{sum(o.startswith('seen') for o in out)} seen")
    return 1 if failed else 0


if __name__ == "__main__":
    if len(sys.argv) != 4:
        print(__doc__.split("\n\n")[1], file=sys.stderr)
        sys.exit(2)
    sys.exit(main(sys.argv[1], Path(sys.argv[2]), Path(sys.argv[3])))
