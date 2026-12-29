#!/usr/bin/env python3
"""Drive the built desktop shell through its own webview (PLAN_1_0 0.3 spike, 0.5 door B; docs/findings/door_b_spike.md),
with tauri-driver (`cargo install tauri-driver`) and WebKitWebDriver (Debian/Ubuntu: webkit2gtk-driver) on Linux,
under an X server with a window manager and a D-Bus session (the single-instance rule uses it), and xdotool for the
save dialog:

    dbus-run-session -- python3 desktop/scripts/drive.py APP_BINARY EMPTY_WORK_FOLDER SCREENSHOT_FOLDER

(DISPLAY set, e.g. `Xvfb :77 & openbox &`). It starts tauri-driver itself (on port 4444) with WORK/app_cwd as the
app's working folder, HOME as WORK/home (so the app's cache, webview data and Anora's settings are WORK's) and
BROWSER as a stand-in that writes each address it is given to WORK/browser.txt; the sample is written to WORK/sample.

It checks: the shell's start screen loaded in its webview from the sidecar (127.0.0.1, the one-time link redeemed);
Open the sample written and opened at /p/<id>/ with its map drawn; a test logged from the page itself and finished,
and the Test section's Log showing it. Then door B's rules (0.5): a blob download and a server download (sent as an
attachment) each open the shell's save dialog proposing the page's file name, and the file lands where the dialog
was told (typed into the real GTK dialog with xdotool), never in the working folder; a blob whose address the page
revokes at once (as Settings' export and the Report do) still saves; a cancelled dialog leaves no file anywhere; an
outside link, an outside target=_blank link and an outside window.open go to the system's browser and leave the
webview where it was; the manual from target=_blank and window.open opens in the same window, and its "Back to
Anora" link leads back to the project; a file: address is
refused; a second launch exits and starts no second sidecar; the start page refuses an inline script (its CSP). The
clipboard is reported as found. A screenshot at each step. Stdlib only."""
from __future__ import annotations

import base64
import contextlib
import json
import os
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


def xdo(*args: str, timeout: float = 30) -> str:
    """xdotool's output ("" when it failed or timed out)."""
    try:
        return subprocess.run(["xdotool", *args], capture_output=True, text=True, timeout=timeout,
                              check=False).stdout.strip()
    except subprocess.TimeoutExpired:
        return ""


def answer_save_dialog(title: str, path: Path | None) -> bool:
    """Wait for the shell's save dialog titled `title`, then type `path` into its name field and press Enter, or
    press Escape when path is None. False when no such window appeared in 30 s."""
    win = xdo("search", "--sync", "--onlyvisible", "--name", f"^{title}$").splitlines()
    if not win:
        return False
    xdo("windowactivate", "--sync", win[0], timeout=10)
    time.sleep(0.7)
    if path is None:
        xdo("key", "--clearmodifiers", "Escape")
    else:
        xdo("key", "--clearmodifiers", "ctrl+a")
        xdo("type", "--delay", "15", str(path))
        time.sleep(0.3)
        xdo("key", "--clearmodifiers", "Return")
    return True


def until(cond, seconds: float = 15) -> bool:
    t = time.monotonic()
    while time.monotonic() - t < seconds:
        if cond():
            return True
        time.sleep(0.2)
    return False


def ours(pattern: str, home: str) -> int:
    """How many running processes match pattern and have this run's HOME (wherever the app is installed)."""
    pids = subprocess.run(["pgrep", "-f", pattern], capture_output=True, text=True, check=False).stdout.split()
    count = 0
    for pid in pids:
        with contextlib.suppress(OSError):
            count += f"HOME={home}".encode() in Path(f"/proc/{pid}/environ").read_bytes().split(b"\0")
    return count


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
SITES = """window.__doorb = {}; const box = document.createElement('div'); box.id = 'doorb-box';
  box.style = 'position:fixed;top:0;left:0;z-index:99999;background:#fff';
  const add = (tag, id, props) => { const e = Object.assign(document.createElement(tag), {id, textContent: id}, props);
    box.append(e, ' '); return e; };
  add('a', 'doorb-blob', {href: URL.createObjectURL(new Blob(['a,b\\n1,2\\n'], {type: 'text/csv'})),
    download: 'door_b.csv'});
  add('a', 'doorb-cancel', {href: URL.createObjectURL(new Blob(['x\\n'], {type: 'text/csv'})),
    download: 'door_b_cancelled.csv'});
  add('button', 'doorb-revoked', {onclick: () => {   // as Settings' export and the Report save: revoked at once
    const url = URL.createObjectURL(new Blob(['{"v": 1}'], {type: 'application/json'}));
    const a = document.createElement('a'); a.href = url; a.download = 'door_b_revoked.json'; a.click();
    URL.revokeObjectURL(url); }});
  add('a', 'doorb-server', {href: arguments[0], download: ''});
  add('a', 'doorb-out', {href: 'https://example.org/anora-door-b/same-window'});
  add('a', 'doorb-out-blank', {href: 'https://example.org/anora-door-b/blank', target: '_blank', rel: 'noreferrer'});
  add('button', 'doorb-out-open', {onclick: () => {
    window.__doorb.outOpen = String(window.open('https://example.org/anora-door-b/open', '_blank')); }});
  add('a', 'doorb-file', {href: 'file:///etc/hostname'});
  add('a', 'doorb-blank', {href: 'manual/', target: '_blank', rel: 'noopener'});
  add('button', 'doorb-open', {onclick: () => {
    window.__doorb.open = String(window.open(new URL('manual/', document.baseURI).href, '_blank', 'noopener')); }});
  add('button', 'doorb-clip', {onclick: () => {
    if (!navigator.clipboard) { window.__doorb.clip = 'navigator.clipboard is undefined'; return; }
    navigator.clipboard.writeText('anora door B').then(() => { window.__doorb.clip = 'resolved'; },
      (e) => { window.__doorb.clip = 'refused: ' + e; }); }});
  document.body.appendChild(box);"""


def main(app: str, work: Path, shots: Path) -> int:
    cwd, home = work / "app_cwd", work / "home"
    for d in (cwd, home, shots):
        d.mkdir(parents=True, exist_ok=True)
    browser_log = work / "browser.txt"
    stand_in = work / "browser.sh"
    stand_in.write_text(f'#!/bin/sh\nprintf "%s\\n" "$1" >> "{browser_log}"\n', encoding="utf-8")
    stand_in.chmod(0o755)
    env = {**os.environ, "HOME": str(home), "XDG_CONFIG_HOME": str(home / ".config"),
           "XDG_CACHE_HOME": str(home / ".cache"), "XDG_DATA_HOME": str(home / ".local" / "share"),
           "BROWSER": str(stand_in)}
    for k in ("XDG_CURRENT_DESKTOP", "DESKTOP_SESSION", "KDE_FULL_SESSION", "GNOME_DESKTOP_SESSION_ID"):
        env.pop(k, None)                    # so xdg-open hands addresses to $BROWSER
    driver_err = work / "driver.err"
    driver = subprocess.Popen([shutil.which("tauri-driver") or "tauri-driver", "--port", "4444"], cwd=cwd, env=env,
                              stderr=driver_err.open("w"))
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

        # door B's rules, each from a real click (WebDriver's element click, which carries the user's gesture as a
        # person's click does)
        project = s.url()
        handles = len(s.s("GET", "/window/handles"))
        sites = f"api/analyses/{logged}/code/python?download=1"
        s.js(SITES, sites)
        saved, waiting = work / "saved", home / ".cache" / "org.anora.desktop" / "downloads"
        saved.mkdir(exist_ok=True)

        def click(name: str) -> None:
            el = s.s("POST", "/element", {"using": "css selector", "value": f"#{name}"})
            s.s("POST", f"/element/{next(iter(el.values()))}/click", {})

        def waiting_files() -> list[str]:
            return sorted(str(p.relative_to(waiting)) for p in waiting.rglob("*") if p.is_file()) if waiting.is_dir() \
                else []

        for name, file, want in (("doorb-blob", "door_b.csv", "a,b\n1,2\n"),
                                 ("doorb-revoked", "door_b_revoked.json", '{"v": 1}'),
                                 ("doorb-server", f"anora_test_{logged}.py", None)):
            click(name)
            picked = saved / f"picked_{file}"
            asked = answer_save_dialog(f"Save {file}", picked)
            ok(asked, f"{name}: the shell's save dialog opened, titled 'Save {file}' (the page's file name)")
            got = until(picked.is_file) and picked.read_text(encoding="utf-8")
            ok(bool(got) and (want is None or got == want),
               f"{name}: the file landed where the dialog was told ({picked.name}, {len(got or '')} characters"
               f"{'' if want is None else ', as the page made it'})")
            ok(until(lambda: not waiting_files(), 5), f"{name}: nothing left waiting in the app's cache "
                                                      f"({waiting_files()})")
        click("doorb-cancel")
        ok(answer_save_dialog("Save door_b_cancelled.csv", None), "doorb-cancel: the save dialog opened; Escape")
        ok(until(lambda: not waiting_files(), 5) and not list(saved.glob("*cancelled*")),
           f"doorb-cancel: a cancelled dialog leaves the file nowhere (waiting: {waiting_files()})")
        ok(sorted(p.name for p in cwd.iterdir()) == [], f"no download landed in the app's working folder "
                                                         f"({sorted(p.name for p in cwd.iterdir())})")
        ok(s.url() == project, "the page stayed at its address through the downloads")
        s.shot(shots / "5_after_downloads.png")

        def browser() -> list[str]:
            return browser_log.read_text(encoding="utf-8").split() if browser_log.is_file() else []

        for name, addr in (("doorb-out", "https://example.org/anora-door-b/same-window"),
                           ("doorb-out-blank", "https://example.org/anora-door-b/blank"),
                           ("doorb-out-open", "https://example.org/anora-door-b/open")):
            click(name)
            ok(until(lambda a=addr: a in browser(), 10), f"{name}: the system's browser was given {addr}")
            ok(s.url() == project, f"{name}: the webview stayed at its address ({s.url()})")
        click("doorb-file")
        time.sleep(2)
        ok(s.url() == project and "file:" not in " ".join(browser()), "a file: address is refused: the webview "
                                                                       "stayed and nothing was opened")
        ok(len(s.s("GET", "/window/handles")) == handles, "no window was opened by any of them")

        for name in ("doorb-blank", "doorb-open"):
            click(name)
            went = s.wait("return location.pathname.endsWith('/manual/') && location.href", 20)
            ok(bool(went), f"{name}: the manual opened in the same window ({went})")
            ok(len(s.s("GET", "/window/handles")) == handles, f"{name}: no second window")
            if name == "doorb-blank":
                s.shot(shots / "6_manual_same_window.png")
            # the way back a person has: the manual's own "Back to Anora" link (manual/theme/main.html)
            el = s.s("POST", "/element", {"using": "link text", "value": "Back to Anora"})
            s.s("POST", f"/element/{next(iter(el.values()))}/click", {})
            back = s.wait("return !!document.querySelector('.stage') && location.href", 60)
            ok(str(back).split("#")[0] == project.split("#")[0],   # the map writes its own state in the hash
               f"{name}: the manual's Back to Anora link led back to the project ({back})")
            s.js(SITES, sites)
        click("doorb-clip")
        time.sleep(1)
        seen = s.js("return window.__doorb") or {}
        if shutil.which("xclip"):
            got = subprocess.run(["xclip", "-o", "-selection", "clipboard"], capture_output=True, text=True, timeout=10,
                                 check=False)
            seen["clip"] = f"{seen.get('clip')}; the system clipboard holds {got.stdout!r}"
        found(f"navigator.clipboard.writeText from a click: {seen.get('clip')}")

        second = subprocess.run([app], capture_output=True, text=True, timeout=60, env=env, cwd=cwd, check=False)
        sidecars = str(ours("anora_sidecar.py", env["HOME"]))
        ok(second.returncode == 0 and "a second launch" in driver_err.read_text(encoding="utf-8", errors="replace"),
           f"a second launch exited ({second.returncode}) and the first window was brought forward")
        ok(sidecars == "1", f"one sidecar runs after the second launch ({sidecars})")
        ok(s.url().split("#")[0] == project.split("#")[0], "the first window still shows the project")

        s.s("POST", "/url", {"url": "tauri://localhost/index.html"})
        csp = s.wait("return location.protocol === 'tauri:' && document.getElementById('title') && (() => { "
                     "const e = document.createElement('script'); e.textContent = 'window.__inline = 1'; "
                     "document.head.append(e); return window.__inline === 1 ? 'ran' : 'refused'; })()", 20)
        ok(csp == "refused", f"the shell's start page refuses an inline script (its CSP): {csp}")
        s.shot(shots / "7_start_page.png")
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
