//! Door B's shell (PLAN_1_0 0.3, the door B spike; docs/findings/door_b_spike.md).
//!
//! It starts the sidecar (python-build-standalone with Anora installed, bundled as the resource `sidecar/`) as
//! `python -I sidecar/anora_sidecar.py`, shows its own "Starting Anora" page, reads the sidecar's output until the
//! line holding the start screen's one-time link (`http://127.0.0.1:<port>/?once=<code>`, anora.server.token) and
//! opens that link in its own webview, never in a browser, so the launch's cookie lands in the webview. The link is
//! never written anywhere else (it is a one-time secret).
//!
//! Stopping: the sidecar stops when its input closes (desktop/sidecar/anora_sidecar.py). On the window's close the
//! shell closes that pipe, waits up to STOP_SECONDS for the sidecar to stop and then kills it; if the shell itself
//! crashes or is killed, the system closes the pipe and the sidecar stops on its own. If the sidecar ends first, the
//! shell's page says so with the end of its error output.

#![cfg_attr(not(debug_assertions), windows_subsystem = "windows")]

use std::collections::VecDeque;
use std::io::{BufRead, BufReader};
use std::path::PathBuf;
use std::process::{Child, Command, Stdio};
use std::sync::{Arc, Mutex};
use std::time::{Duration, Instant};

use std::sync::OnceLock;

use tauri::webview::PageLoadEvent;
use tauri::{Manager, RunEvent, Url, WebviewUrl, WebviewWindow, WebviewWindowBuilder};

const STOP_SECONDS: u64 = 8;
const READY_SECONDS: u64 = 120;
const TAIL_LINES: usize = 40;

struct Sidecar(Mutex<Option<Child>>);

/// When the shell started, for the one timing line it writes (the start screen's page loaded, in ms).
static STARTED: OnceLock<Instant> = OnceLock::new();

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
    cmd.arg("-I")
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
        for line in BufReader::new(stderr).lines().map_while(Result::ok) {
            eprintln!("sidecar: {line}");
            let mut t = err_tail.lock().unwrap();
            t.push_back(line);
            if t.len() > TAIL_LINES {
                t.pop_front();
            }
        }
    });

    let ready = Arc::new(Mutex::new(false));
    let ready_out = ready.clone();
    let w = window.clone();
    std::thread::spawn(move || {
        // read every line to the end, so the sidecar never blocks on a full pipe
        for line in BufReader::new(stdout).lines().map_while(Result::ok) {
            let mut r = ready_out.lock().unwrap();
            if !*r {
                if let Some(url) = one_time_link(&line) {
                    *r = true;
                    eprintln!("anora-desktop: start screen ready after {} ms", started.elapsed().as_millis());
                    let _ = w.navigate(url);
                    continue;
                }
            }
            println!("sidecar: {line}");
        }
        let detail = tail.lock().unwrap().iter().cloned().collect::<Vec<_>>().join("\n");
        if *ready_out.lock().unwrap() {
            say(&w, "Anora's server stopped", "Close this window and open Anora again.", &detail);
        } else {
            say(&w, "Anora could not start", "Its server stopped before the start screen was ready.", &detail);
        }
    });

    let w = window.clone();
    std::thread::spawn(move || {
        std::thread::sleep(Duration::from_secs(READY_SECONDS));
        if !*ready.lock().unwrap() {
            say(&w, "Anora is slow to start", "Its server has not answered yet; it may still.", "");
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
        .setup(|app| {
            let window = WebviewWindowBuilder::new(app, "main", WebviewUrl::App("index.html".into()))
                .title("Anora")
                .inner_size(1280.0, 860.0)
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
