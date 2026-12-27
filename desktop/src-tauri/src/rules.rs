//! What the shell lets its webview do (PLAN_1_0 0.5, door B; docs/findings/door_b_spike.md): which addresses it may
//! show, which go to the system's browser, and where a download waits until the person says where it goes. Pure
//! functions, so the rules are tested here without a window.
//!
//! The webview shows only two things: the shell's own start page (`tauri://localhost`; `http(s)://tauri.localhost`
//! on Windows) and Anora's page from the sidecar (`http://127.0.0.1:<its port>`, and that origin's `blob:` addresses,
//! which its downloads use). An `http`, `https` or `mailto` address anywhere else is outside the app: the system
//! opens it (the browser, or the mail program for the chain badge's `mailto:` link, which only opens a draft). Every
//! other address is refused.

use std::collections::{HashMap, VecDeque};
use std::path::{Path, PathBuf};

use tauri::Url;

/// What to do with an address the webview is asked to show.
#[derive(Clone, Copy, Debug, PartialEq)]
pub enum Go {
    /// Show it in the webview.
    Show,
    /// Leave the webview where it is; the system opens the address.
    Outside,
    /// Leave the webview where it is; nothing opens.
    Refuse,
}

/// The shell's own start page (desktop/src/index.html), as Tauri serves it on each platform.
pub fn start_page(url: &Url) -> bool {
    match url.scheme() {
        "tauri" => url.host_str() == Some("localhost"),
        "http" | "https" => url.host_str() == Some("tauri.localhost"),
        _ => false,
    }
}

/// Anora's page from the sidecar on `port` (None until the sidecar has said it), or a `blob:` address it made.
pub fn sidecar(url: &Url, port: Option<u16>) -> bool {
    let Some(port) = port else { return false };
    let inner;
    let url = if url.scheme() == "blob" {
        match Url::parse(url.path()) {
            Ok(u) => {
                inner = u;
                &inner
            }
            Err(_) => return false,
        }
    } else {
        url
    };
    url.scheme() == "http" && url.host_str() == Some("127.0.0.1") && url.port() == Some(port)
}

/// An address the system should open rather than the webview: `http` or `https` with a host, or `mailto`.
pub fn outside(url: &Url) -> bool {
    match url.scheme() {
        "http" | "https" => url.host_str().is_some_and(|h| !h.is_empty()),
        "mailto" => true,
        _ => false,
    }
}

/// The navigation rule: what to do when the webview is about to show `url` in its own window.
pub fn navigation(url: &Url, port: Option<u16>) -> Go {
    if start_page(url) || sidecar(url, port) {
        Go::Show
    } else if outside(url) {
        Go::Outside
    } else {
        Go::Refuse
    }
}

/// The new-window rule (`target="_blank"`, `window.open`): Anora's own pages open in the same window (Show), outside
/// addresses in the system's browser, anything else nowhere. The shell's start page is never opened this way.
pub fn new_window(url: &Url, port: Option<u16>) -> Go {
    if sidecar(url, port) && url.scheme() == "http" {
        Go::Show
    } else if outside(url) {
        Go::Outside
    } else {
        Go::Refuse
    }
}

/// The file name a download suggests (the last part of the path the webview proposed), never a folder or empty:
/// "download" then.
pub fn suggested_name(proposed: &Path) -> String {
    match proposed.file_name().and_then(|n| n.to_str()) {
        Some(n) if !n.trim().is_empty() && n != "." && n != ".." => n.to_string(),
        _ => "download".to_string(),
    }
}

/// Where download number `n` waits until the person picks its place: its own folder in `dir`, under its own name, so
/// two downloads of the same name never meet and the name the save dialog proposes is the page's.
pub fn waiting_place(dir: &Path, n: u64, proposed: &Path) -> PathBuf {
    dir.join(n.to_string()).join(suggested_name(proposed))
}

/// Downloads under way, by address, each address's in the order they were asked for. A finished download names its
/// waiting place on Windows and Linux, but on macOS only its address (wry gives WKWebView's path as empty), so two of
/// the same address at once (a double click on a server link) are matched in turn, never one in place of the other.
#[derive(Default)]
pub struct Pending(HashMap<String, VecDeque<PathBuf>>);

impl Pending {
    pub fn add(&mut self, url: &str, place: PathBuf) {
        self.0.entry(url.to_string()).or_default().push_back(place);
    }

    /// The waiting place of a download of `url` that finished: `path` when the webview gives it (and that place is no
    /// longer waiting), else the oldest still waiting for `url`; None when none is.
    pub fn finish(&mut self, url: &str, path: Option<PathBuf>) -> Option<PathBuf> {
        let queue = self.0.get_mut(url);
        let got = match (path, queue) {
            (Some(p), Some(q)) => {
                if let Some(i) = q.iter().position(|x| *x == p) {
                    q.remove(i);
                }
                Some(p)
            }
            (Some(p), None) => Some(p),
            (None, Some(q)) => q.pop_front(),
            (None, None) => None,
        };
        if self.0.get(url).is_some_and(|q| q.is_empty()) {
            self.0.remove(url);
        }
        got
    }
}

/// Move a finished download from where it waited to the place the person picked (a copy when the two are on
/// different drives), then remove its waiting folder.
pub fn deliver(waiting: &Path, chosen: &Path) -> std::io::Result<()> {
    if std::fs::rename(waiting, chosen).is_err() {
        std::fs::copy(waiting, chosen)?;
        let _ = std::fs::remove_file(waiting);
    }
    drop_waiting(waiting);
    Ok(())
}

/// Remove a download that was not wanted (the dialog cancelled, or the download failed) and its waiting folder.
pub fn drop_waiting(waiting: &Path) {
    let _ = std::fs::remove_file(waiting);
    if let Some(folder) = waiting.parent() {
        let _ = std::fs::remove_dir(folder); // only when empty
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    fn u(s: &str) -> Url {
        Url::parse(s).unwrap()
    }

    #[test]
    fn the_webview_shows_only_the_start_page_and_the_sidecar() {
        let p = Some(8750);
        assert_eq!(navigation(&u("tauri://localhost/index.html"), p), Go::Show);
        assert_eq!(navigation(&u("http://tauri.localhost/index.html"), p), Go::Show); // Windows
        assert_eq!(navigation(&u("http://127.0.0.1:8750/?once=abc"), p), Go::Show);
        assert_eq!(navigation(&u("http://127.0.0.1:8750/p/2d81f2981997/"), p), Go::Show);
        assert_eq!(navigation(&u("blob:http://127.0.0.1:8750/6f1c-4b"), p), Go::Show);
        // before the sidecar has said its port, only the start page
        assert_eq!(navigation(&u("http://127.0.0.1:8750/"), None), Go::Outside);
        assert_eq!(navigation(&u("tauri://localhost/index.html"), None), Go::Show);
    }

    #[test]
    fn outside_addresses_go_to_the_system_and_the_rest_are_refused() {
        let p = Some(8750);
        assert_eq!(navigation(&u("https://gadm.org/license.html"), p), Go::Outside);
        assert_eq!(navigation(&u("http://127.0.0.1:8751/"), p), Go::Outside); // another Anora, door A
        assert_eq!(navigation(&u("http://localhost:8750/"), p), Go::Outside); // not the sidecar's own origin
        assert_eq!(navigation(&u("mailto:rn@example.org?subject=log"), p), Go::Outside);
        assert_eq!(navigation(&u("blob:https://example.org/6f1c"), p), Go::Refuse);
        assert_eq!(navigation(&u("file:///etc/passwd"), p), Go::Refuse);
        assert_eq!(navigation(&u("data:text/html,<p>x</p>"), p), Go::Refuse);
        assert_eq!(navigation(&u("javascript:alert(1)"), p), Go::Refuse);
        assert_eq!(navigation(&u("about:blank"), p), Go::Refuse);
        assert_eq!(navigation(&u("tauri://example.org/"), p), Go::Refuse);
        assert_eq!(navigation(&u("ftp://example.org/x"), p), Go::Refuse);
    }

    #[test]
    fn new_windows_open_anora_in_the_same_window_and_the_rest_outside() {
        let p = Some(8750);
        assert_eq!(new_window(&u("http://127.0.0.1:8750/manual/"), p), Go::Show);
        assert_eq!(new_window(&u("https://data.humdata.org/dataset/x"), p), Go::Outside);
        assert_eq!(new_window(&u("tauri://localhost/index.html"), p), Go::Refuse);
        assert_eq!(new_window(&u("blob:http://127.0.0.1:8750/6f1c"), p), Go::Refuse);
        assert_eq!(new_window(&u("file:///tmp/x"), p), Go::Refuse);
    }

    #[test]
    fn a_download_waits_under_its_own_name_in_its_own_folder() {
        let dir = Path::new("/w");
        assert_eq!(waiting_place(dir, 3, Path::new("/home/rn/Downloads/anora_test_root-1.py")),
                   Path::new("/w/3/anora_test_root-1.py"));
        assert_eq!(waiting_place(dir, 4, Path::new("/home/rn/Downloads/")), Path::new("/w/4/Downloads"));
        assert_eq!(waiting_place(dir, 5, Path::new("")), Path::new("/w/5/download"));
        assert_eq!(waiting_place(dir, 6, Path::new("/")), Path::new("/w/6/download"));
        assert_eq!(waiting_place(dir, 7, Path::new("..")), Path::new("/w/7/download"));
    }

    #[test]
    fn two_downloads_of_one_address_finish_each_with_its_own_place() {
        let (a, b, c) = (PathBuf::from("/w/1/t.md"), PathBuf::from("/w/2/t.md"), PathBuf::from("/w/3/x.csv"));
        let url = "http://127.0.0.1:8750/api/rounds/r1/markdown";
        // macOS: no path, so in the order asked
        let mut p = Pending::default();
        p.add(url, a.clone());
        p.add(url, b.clone());
        p.add("http://127.0.0.1:8750/x.csv", c.clone());
        assert_eq!(p.finish(url, None), Some(a.clone()));
        assert_eq!(p.finish(url, None), Some(b.clone()));
        assert_eq!(p.finish(url, None), None);
        assert_eq!(p.finish("http://127.0.0.1:8750/x.csv", None), Some(c));
        assert!(p.0.is_empty());
        // Windows and Linux: the path the webview gives, whatever the order
        p.add(url, a.clone());
        p.add(url, b.clone());
        assert_eq!(p.finish(url, Some(b.clone())), Some(b));
        assert_eq!(p.finish(url, None), Some(a));
        assert!(p.0.is_empty());
    }

    #[test]
    fn delivering_moves_the_file_and_removes_its_waiting_folder() {
        let root = std::env::temp_dir().join(format!("anora-rules-{}", std::process::id()));
        let waiting = waiting_place(&root.join("waiting"), 1, Path::new("x/door_b.csv"));
        std::fs::create_dir_all(waiting.parent().unwrap()).unwrap();
        std::fs::write(&waiting, "a,b\n1,2\n").unwrap();
        let chosen = root.join("picked.csv");
        deliver(&waiting, &chosen).unwrap();
        assert_eq!(std::fs::read_to_string(&chosen).unwrap(), "a,b\n1,2\n");
        assert!(!waiting.exists() && !waiting.parent().unwrap().exists());

        // cancelled: the file and its folder go, the folder of all waiting downloads stays
        let other = waiting_place(&root.join("waiting"), 2, Path::new("y.csv"));
        std::fs::create_dir_all(other.parent().unwrap()).unwrap();
        std::fs::write(&other, "z").unwrap();
        drop_waiting(&other);
        assert!(!other.parent().unwrap().exists() && root.join("waiting").is_dir());

        // a place that cannot be written: an error, and the download still waits (the person may pick again)
        let third = waiting_place(&root.join("waiting"), 3, Path::new("z.csv"));
        std::fs::create_dir_all(third.parent().unwrap()).unwrap();
        std::fs::write(&third, "z").unwrap();
        assert!(deliver(&third, &root.join("no such folder").join("z.csv")).is_err());
        assert!(third.exists());
        std::fs::remove_dir_all(&root).unwrap();
    }
}
