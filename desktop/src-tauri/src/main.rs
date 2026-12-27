//! Door B's shell (PLAN_1_0 0.3, the door B spike; docs/findings/door_b_spike.md).
//!
//! It starts the sidecar (python-build-standalone with Anora installed, bundled as the resource `sidecar/`) as
//! `python -I -X utf8 sidecar/anora_sidecar.py` (`-X utf8`, which isolated mode keeps, so its piped output is UTF-8 and
//! not Windows' ANSI code page, where a folder or country name outside it would fail the build), shows its own "Starting Anora" page, reads the sidecar's output until the
//! line holding the start screen's one-time link (`http://127.0.0.1:<port>/?once=<code>`, anora.server.token) and
//! opens that link in its own webview, never in a browser, so the launch's cookie lands in the webview. The link is
//! never written anywhere else (it is a one-time secret).
//!
//! Stopping: the sidecar stops when its input closes (desktop/sidecar/anora_sidecar.py). On the window's close the
//! shell closes that pipe, waits up to STOP_SECONDS for the sidecar to stop and then kills it; if the shell itself
//! crashes or is killed, the system closes the pipe and the sidecar stops on its own. If the sidecar ends first, the
//! shell's page says so with the end of its error output, and that message stays: the slow-start notice is shown only
//! while the sidecar is still starting (`Phase`). A line of its output that is not UTF-8 is decoded lossily, never taken
//! as the end, so the pipes are drained for as long as the sidecar runs.
//!
//! What the webview may do (PLAN_1_0 0.5, door B; the rules and their tests in `rules.rs`): it shows only the start
//! page and the sidecar's origin; an outside link opens in the system's browser (`tauri-plugin-opener`, called from
//! here, never from the page); `target="_blank"` and `window.open` of Anora's own pages open in the same window. A
//! download waits in the app's cache folder until the person picks its place in a save dialog
//! (`tauri-plugin-dialog`, called from here), so nothing lands unasked in the working folder; cancelled, it is
//! removed. Anora's page is given none of the shell's commands (capabilities/default.json grants nothing). A second
//! launch focuses the first window (`tauri-plugin-single-instance`) instead of starting a second sidecar.

#![cfg_attr(not(debug_assertions), windows_subsystem = "windows")]

mod rules;

use std::collections::{HashMap, VecDeque};
use std::io::{BufRead, BufReader, ErrorKind, Read};
use std::path::PathBuf;
use std::process::{Child, Command, Stdio};
use std::sync::atomic::{AtomicU64, Ordering};
use std::sync::{Arc, Mutex};
use std::time::{Duration, Instant};

use std::sync::OnceLock;

use rules::Go;
use tauri::webview::{DownloadEvent, NewWindowResponse, PageLoadEvent};
use tauri::{AppHandle, Manager, RunEvent, Url, WebviewUrl, WebviewWindow, WebviewWindowBuilder};
use tauri_plugin_dialog::{DialogExt, MessageDialogKind};
use tauri_plugin_opener::OpenerExt;

const STOP_SECONDS: u64 = 8;
const READY_SECONDS: u64 = 120;
const TAIL_LINES: usize = 40;

struct Sidecar(Mutex<Option<Child>>);

/// Where the sidecar is, shared by the thread reading its output and the slow-start timer.
#[derive(Clone, Copy, Debug, PartialEq)]
enum Phase {
    Starting,
    Ready,
    Ended,
}

/// What the page says when the sidecar's output ends, from the phase it had reached; the phase becomes Ended.
fn on_end(phase: &mut Phase) -> (&'static str, &'static str) {
    let was = std::mem::replace(phase, Phase::Ended);
    if was == Phase::Ready {
        ("Anora's server stopped", "Close this window and open Anora again.")
    } else {
        ("Anora could not start", "Its server stopped before the start screen was ready.")
    }
}

/// What the page says READY_SECONDS after the start: something only while the sidecar is still starting, so a
/// message saying it ended (with its error) is never replaced.
fn on_slow(phase: Phase) -> Option<(&'static str, &'static str)> {
    (phase == Phase::Starting).then_some(("Anora is slow to start", "Its server has not answered yet; it may still."))
}

/// Call `each` with every line of `r` to its end. A line that is not UTF-8 is decoded lossily rather than taken as the
/// end, so the pipe is read until the sidecar closes it and the sidecar never blocks on a full pipe.
fn each_line(r: impl Read, mut each: impl FnMut(String)) {
    let mut r = BufReader::new(r);
    let mut buf = Vec::new();
    loop {
        buf.clear();
        match r.read_until(b'\n', &mut buf) {
            Ok(0) => return,
            Ok(_) => {
                if buf.last() == Some(&b'\n') {
                    buf.pop();
                    if buf.last() == Some(&b'\r') {
                        buf.pop();
                    }
                }
                each(String::from_utf8_lossy(&buf).into_owned());
            }
            Err(e) if e.kind() == ErrorKind::Interrupted => continue,
            Err(_) => return,
        }
    }
}

/// When the shell started, for the one timing line it writes (the start screen's page loaded, in ms).
static STARTED: OnceLock<Instant> = OnceLock::new();

/// The sidecar's port, once its one-time link is read: the origin the webview may show.
static PORT: OnceLock<u16> = OnceLock::new();

fn port() -> Option<u16> {
    PORT.get().copied()
}

/// Downloads waiting for the person to pick their place (rules::waiting_place).
struct Waiting {
    dir: PathBuf,
    next: AtomicU64,
    by_url: Mutex<HashMap<String, PathBuf>>,
    last_folder: Mutex<Option<PathBuf>>,
}

/// Hand an address to the system (the browser, or the mail program for `mailto:`); its scheme and host are written
/// to the shell's output, never its path.
fn open_outside(app: &AppHandle, url: &Url) {
    eprintln!("anora-desktop: opened outside the app: {}:{}", url.scheme(), url.host_str().unwrap_or(""));
    if let Err(e) = app.opener().open_url(url.as_str(), None::<&str>) {
        eprintln!("anora-desktop: the system could not open it: {e}");
    }
}

/// A new window was asked for (target="_blank", window.open): Anora's own pages open in this window, outside
/// addresses in the system's browser, anything else nowhere (rules::new_window).
fn new_window(app: &AppHandle, url: Url) {
    match rules::new_window(&url, port()) {
        Go::Show => {
            let app = app.clone();
            std::thread::spawn(move || {
                if let Some(w) = app.get_webview_window("main") {
                    let _ = w.navigate(url);
                }
            });
        }
        Go::Outside => open_outside(app, &url),
        Go::Refuse => eprintln!("anora-desktop: refused a new window for a {}: address", url.scheme()),
    }
}

/// The webview is about to download `url` to `proposed` (its suggestion): it goes to its waiting place instead.
fn download_requested(w: &Waiting, url: &Url, proposed: &mut PathBuf) -> bool {
    let place = rules::waiting_place(&w.dir, w.next.fetch_add(1, Ordering::Relaxed), proposed);
    if let Some(folder) = place.parent() {
        if let Err(e) = std::fs::create_dir_all(folder) {
            eprintln!("anora-desktop: no folder for a download ({e}); not downloaded");
            return false;
        }
    }
    eprintln!("anora-desktop: download requested: {}", rules::suggested_name(&place));
    w.by_url.lock().unwrap().insert(url.to_string(), place.clone());
    *proposed = place;
    true
}

/// A download finished (or failed): ask where it goes, in a save dialog proposing its own name.
fn download_finished(app: &AppHandle, w: &Arc<Waiting>, url: &Url, path: Option<PathBuf>, success: bool) {
    let known = w.by_url.lock().unwrap().remove(url.as_str());
    let Some(waiting) = path.or(known) else { return };
    let name = rules::suggested_name(&waiting);
    if !success || !waiting.is_file() {
        rules::drop_waiting(&waiting);
        app.dialog()
            .message(format!("{name} could not be downloaded. Try again; if it fails again, the server's log says why."))
            .title("Anora")
            .kind(MessageDialogKind::Error)
            .show(|_| {});
        return;
    }
    let mut dialog = app.dialog().file().set_title(format!("Save {name}")).set_file_name(&name);
    if let Some(window) = app.get_webview_window("main") {
        dialog = dialog.set_parent(&window);
    }
    let folder = w.last_folder.lock().unwrap().clone().or_else(|| app.path().download_dir().ok());
    if let Some(folder) = folder {
        dialog = dialog.set_directory(folder);
    }
    let (app, w) = (app.clone(), w.clone());
    dialog.save_file(move |chosen| {
        let Some(chosen) = chosen.and_then(|c| c.into_path().ok()) else {
            eprintln!("anora-desktop: download not saved: {name} (the dialog was cancelled)");
            rules::drop_waiting(&waiting);
            return;
        };
        match rules::deliver(&waiting, &chosen) {
            Ok(()) => {
                eprintln!("anora-desktop: download saved: {name}");
                *w.last_folder.lock().unwrap() = chosen.parent().map(PathBuf::from);
            }
            Err(e) => {
                rules::drop_waiting(&waiting);
                app.dialog()
                    .message(format!("Anora could not save {name} at {}: {e}. Download it again and pick another place.",
                                     chosen.display()))
                    .title("Anora")
                    .kind(MessageDialogKind::Error)
                    .show(|_| {});
            }
        }
    });
}

/// The interpreter and the entry inside the bundled resource folder.
fn sidecar_paths(resources: PathBuf) -> (PathBuf, PathBuf) {
    let side = resources.join("sidecar");
    let python = if cfg!(windows) {
        side.join("python").join("python.exe")
    } else {
        side.join("python").join("bin").join("python3")
    };
    (python, side.join("anora_sidecar.py"))
}

/// The one-time link in a line of the sidecar's output, if the line holds one.
fn one_time_link(line: &str) -> Option<Url> {
    let start = line.find("http://127.0.0.1:")?;
    let link: String = line[start..].chars().take_while(|c| !c.is_whitespace()).collect();
    if !link.contains("/?once=") {
        return None;
    }
    Url::parse(&link).ok()
}

/// Show a message on the shell's own page (before the link opened) or over Anora's page (after).
fn say(window: &WebviewWindow, title: &str, what: &str, detail: &str) {
    let js = format!(
        "(function(t,w,d){{var e=document.getElementById('title');if(!e){{document.body.innerHTML=\
         '<div style=\"font-family:system-ui,sans-serif;max-width:40rem;margin:4rem auto;line-height:1.5\">\
         <h1 id=title></h1><p id=what></p><pre id=detail style=\"white-space:pre-wrap\"></pre></div>';\
         e=document.getElementById('title');}}e.textContent=t;document.getElementById('what').textContent=w;\
         var p=document.getElementById('detail');p.textContent=d;p.hidden=!d;}})({},{},{})",
        js_string(title),
        js_string(what),
        js_string(detail)
    );
    let _ = window.eval(js);
}

fn js_string(s: &str) -> String {
    let mut out = String::from("\"");
    for c in s.chars() {
        match c {
            '"' => out.push_str("\\\""),
            '\\' => out.push_str("\\\\"),
            '\n' => out.push_str("\\n"),
            '<' => out.push_str("\\u003c"),
            c if (c as u32) < 0x20 => out.push_str(&format!("\\u{:04x}", c as u32)),
            c => out.push(c),
        }
    }
    out.push('"');
    out
}

fn start_sidecar(app: &tauri::App, window: WebviewWindow) -> Result<Child, String> {
    let resources = app.path().resource_dir().map_err(|e| e.to_string())?;
    let (python, entry) = sidecar_paths(resources);
    let mut cmd = Command::new(&python);
    cmd.args(["-I", "-X", "utf8"])
        .arg(&entry)
        .stdin(Stdio::piped())
        .stdout(Stdio::piped())
        .stderr(Stdio::piped());
    #[cfg(windows)]
    {
        use std::os::windows::process::CommandExt;
        cmd.creation_flags(0x0800_0000); // CREATE_NO_WINDOW: python.exe is a console program
    }
    let started = Instant::now();
    let mut child = cmd
        .spawn()
        .map_err(|e| format!("{}: {e}", python.display()))?;
    let stdout = child.stdout.take().expect("piped");
    let stderr = child.stderr.take().expect("piped");
    let tail: Arc<Mutex<VecDeque<String>>> = Arc::new(Mutex::new(VecDeque::new()));

    let err_tail = tail.clone();
    std::thread::spawn(move || {
        each_line(stderr, |line| {
            eprintln!("sidecar: {line}");
            let mut t = err_tail.lock().unwrap();
            t.push_back(line);
            if t.len() > TAIL_LINES {
                t.pop_front();
            }
        });
    });

    let phase = Arc::new(Mutex::new(Phase::Starting));
    let phase_out = phase.clone();
    let w = window.clone();
    std::thread::spawn(move || {
        // read every line to the end, so the sidecar never blocks on a full pipe
        each_line(stdout, |line| {
            let mut p = phase_out.lock().unwrap();
            if *p == Phase::Starting {
                if let Some(url) = one_time_link(&line) {
                    *p = Phase::Ready;
                    let _ = PORT.set(url.port().unwrap_or(80)); // before navigating: the rule lets only it through
                    eprintln!("anora-desktop: start screen ready after {} ms", started.elapsed().as_millis());
                    let _ = w.navigate(url);
                    return;
                }
            }
            println!("sidecar: {line}");
        });
        let detail = tail.lock().unwrap().iter().cloned().collect::<Vec<_>>().join("\n");
        let mut p = phase_out.lock().unwrap(); // held while saying it, so the timer cannot write over it
        let (title, what) = on_end(&mut p);
        say(&w, title, what, &detail);
    });

    let w = window.clone();
    std::thread::spawn(move || {
        std::thread::sleep(Duration::from_secs(READY_SECONDS));
        let p = phase.lock().unwrap();
        if let Some((title, what)) = on_slow(*p) {
            say(&w, title, what, "");
        }
    });
    Ok(child)
}

fn stop_sidecar(app: &tauri::AppHandle) {
    let Some(state) = app.try_state::<Sidecar>() else { return };
    let Some(mut child) = state.0.lock().unwrap().take() else { return };
    drop(child.stdin.take()); // the sidecar stops when its input closes
    let deadline = Instant::now() + Duration::from_secs(STOP_SECONDS);
    while Instant::now() < deadline {
        if let Ok(Some(_)) = child.try_wait() {
            return;
        }
        std::thread::sleep(Duration::from_millis(50));
    }
    let _ = child.kill();
    let _ = child.wait();
}

fn main() {
    STARTED.get_or_init(Instant::now);
    let app = tauri::Builder::default()
        // first, so a second launch stops before it starts a sidecar; it focuses the first launch's window
        .plugin(tauri_plugin_single_instance::init(|app, _args, _cwd| {
            eprintln!("anora-desktop: a second launch; this window is brought forward");
            if let Some(w) = app.get_webview_window("main") {
                let _ = w.unminimize();
                let _ = w.show();
                let _ = w.set_focus();
            }
        }))
        .plugin(tauri_plugin_dialog::init())
        // without its script for the page, which would catch every target="_blank" click and ask the shell over IPC,
        // which Anora's page may not use: such a link is decided by on_new_window instead
        .plugin(tauri_plugin_opener::Builder::new().open_js_links_on_click(false).build())
        .setup(|app| {
            let dir = app.path().app_cache_dir()?.join("downloads");
            let _ = std::fs::remove_dir_all(&dir); // what a crash left waiting
            let waiting = Arc::new(Waiting {
                dir,
                next: AtomicU64::new(1),
                by_url: Mutex::new(HashMap::new()),
                last_folder: Mutex::new(None),
            });
            let (nav, new, down) = (app.handle().clone(), app.handle().clone(), app.handle().clone());
            let window = WebviewWindowBuilder::new(app, "main", WebviewUrl::App("index.html".into()))
                .title("Anora")
                .inner_size(1280.0, 860.0)
                .on_navigation(move |url| match rules::navigation(url, port()) {
                    Go::Show => true,
                    Go::Outside => {
                        open_outside(&nav, url);
                        false
                    }
                    Go::Refuse => {
                        eprintln!("anora-desktop: refused to show a {}: address", url.scheme());
                        false
                    }
                })
                .on_new_window(move |url, _| {
                    new_window(&new, url);
                    NewWindowResponse::Deny
                })
                .on_download(move |_, event| match event {
                    DownloadEvent::Requested { url, destination } => download_requested(&waiting, &url, destination),
                    DownloadEvent::Finished { url, path, success } => {
                        let (app, w) = (down.clone(), waiting.clone());
                        // after this callback returns: the dialog is shown from the main loop, never inside it
                        std::thread::spawn(move || download_finished(&app, &w, &url, path, success));
                        true
                    }
                    _ => true,
                })
                .on_page_load(|_, payload| {
                    let first = payload.url().host_str() == Some("127.0.0.1") && payload.url().path() == "/";
                    if first && payload.event() == PageLoadEvent::Finished {
                        let ms = STARTED.get().map_or(0, |t| t.elapsed().as_millis());
                        eprintln!("anora-desktop: start screen loaded {ms} ms after the shell started");
                    }
                })
                .build()?;
            match start_sidecar(app, window.clone()) {
                Ok(child) => {
                    app.manage(Sidecar(Mutex::new(Some(child))));
                }
                Err(e) => say(&window, "Anora could not start", "Its server could not be run.", &e),
            }
            Ok(())
        })
        .build(tauri::generate_context!())
        .expect("the shell could not be built");
    app.run(|handle, event| {
        if let RunEvent::Exit = event {
            stop_sidecar(handle);
        }
    });
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn a_line_that_is_not_utf8_neither_ends_the_reading_nor_is_dropped() {
        // what Python writes to a pipe on Windows without -X utf8: cp1252, here "Müller" and "Côte"
        let out: &[u8] = b"first\nProject C:\\Users\\M\xfcller\\study: C\xf4te d'Ivoire (CIV)\r\nlast\nno newline";
        let mut lines = Vec::new();
        each_line(out, |l| lines.push(l));
        assert_eq!(lines.len(), 4, "{lines:?}");
        assert_eq!(lines[0], "first");
        assert!(lines[1].starts_with("Project C:\\Users\\M") && lines[1].ends_with("d'Ivoire (CIV)"), "{lines:?}");
        assert_eq!(&lines[2..], ["last", "no newline"]);
    }

    #[test]
    fn utf8_lines_read_as_they_are() {
        let mut lines = Vec::new();
        each_line("Côte d'Ivoire\r\nМосква\n".as_bytes(), |l| lines.push(l));
        assert_eq!(lines, ["Côte d'Ivoire", "Москва"]);
    }

    #[test]
    fn the_slow_notice_never_replaces_the_message_that_the_server_ended() {
        let mut phase = Phase::Starting;
        assert_eq!(on_end(&mut phase).0, "Anora could not start");
        assert_eq!(phase, Phase::Ended);
        assert_eq!(on_slow(phase), None);

        let mut phase = Phase::Ready;
        assert_eq!(on_slow(phase), None);
        assert_eq!(on_end(&mut phase).0, "Anora's server stopped");
        assert_eq!(on_slow(phase), None);

        assert_eq!(on_slow(Phase::Starting).map(|m| m.0), Some("Anora is slow to start"));
    }

    #[test]
    fn the_start_page_has_a_strict_content_security_policy() {
        // the shell's own page (desktop/src/index.html) needs its inline styles and nothing else; Anora's page brings
        // its own policy from the server
        let conf: tauri::utils::config::Config = serde_json::from_str(include_str!("../tauri.conf.json")).unwrap();
        let csp = conf.app.security.csp.expect("a csp").to_string();
        for want in ["default-src 'none'", "script-src 'self'", "base-uri 'none'", "form-action 'none'"] {
            assert!(csp.contains(want), "{want} missing from {csp}");
        }
        assert!(!csp.contains("unsafe-eval") && !csp.contains("script-src 'self' 'unsafe-inline'"), "{csp}");
    }

    #[test]
    fn the_one_time_link_is_found_in_its_line() {
        let url = one_time_link("Anora: open http://127.0.0.1:8750/?once=abc_D-1 in this window").unwrap();
        assert_eq!(url.port(), Some(8750));
        assert_eq!(one_time_link("http://127.0.0.1:8750/ without a code"), None);
    }
}
