//! The engine: one child `foreman follow` for the tray, and one short child for each act that a person chose in a dialog.
//! This file holds no rule and shows nothing.

use std::io::{BufRead, BufReader, Read, Write};
use std::path::{Path, PathBuf};
use std::process::{Child, ChildStdin, Command, Stdio};
use std::sync::Mutex;
use std::time::{Duration, Instant};

/// The four icons of the tray. The names come from `src/screen/tray.mjs`.
#[derive(Clone, Copy, Debug, PartialEq, Eq)]
pub enum Tray {
    Ready,
    Ask,
    Problem,
    Paused,
}

/// One line of the engine.
#[derive(Clone, Debug, PartialEq, Eq)]
pub enum Said {
    /// `screen` names the running screen. A new number means that the open window needs a new address.
    /// `app` is the version that this app should have. None while a new version has no proof yet.
    Tray { tray: Tray, line: String, paused: bool, screen: u64, app: Option<String> },
    /// An address that opens the screen one time. `screen` names it, as in `Tray`. An older engine gives no name, so it is 0.
    Open { url: String, screen: u64 },
    OpenFailed(String),
    /// No new agent starts now, so the app can end.
    Quit,
}

/// Read one line. A line that this app does not know changes nothing.
pub fn parse(line: &str) -> Option<Said> {
    let v: serde_json::Value = serde_json::from_str(line).ok()?;
    let text = |k: &str| v.get(k).and_then(|x| x.as_str());
    let number = |k: &str| v.get(k).and_then(|x| x.as_u64()).unwrap_or(0);
    match text("type")? {
        "tray" => Some(Said::Tray {
            tray: match text("tray")? {
                "ready" => Tray::Ready,
                "ask" => Tray::Ask,
                "paused" => Tray::Paused,
                _ => Tray::Problem,
            },
            line: text("line").unwrap_or_default().chars().take(100).collect(),
            paused: v.get("paused").and_then(|x| x.as_bool()).unwrap_or(false),
            screen: number("screen"),
            app: text("app").map(String::from),
        }),
        "open" => Some(match (text("url"), text("error")) {
            (Some(u), _) => Said::Open { url: u.to_string(), screen: number("screen") },
            (None, e) => Said::OpenFailed(e.unwrap_or("The screen did not open.").to_string()),
        }),
        "quit" => Some(Said::Quit),
        _ => None,
    }
}

/// Where the engine is: the Node program, and `foreman.mjs`.
#[derive(Clone, Debug, PartialEq, Eq)]
pub struct Place {
    pub node: PathBuf,
    pub foreman: PathBuf,
}

/// The installer writes `engine.json` beside this app. In a debug build, a developer can set two variables instead.
pub fn place(dir: &Path, env: impl Fn(&str) -> Option<String>) -> Result<Place, String> {
    if let Some(f) = env("FOREMAN_PROGRAM").filter(|_| cfg!(debug_assertions)) {
        let node = env("FOREMAN_NODE").unwrap_or_else(|| "node".into());
        return Ok(Place { node: node.into(), foreman: f.into() });
    }
    let file = dir.join("engine.json");
    let text = std::fs::read_to_string(&file)
        .map_err(|_| format!("Foreman is not complete: {} is not there. Install it again from Metorite.", file.display()))?;
    let v: serde_json::Value = serde_json::from_str(&text)
        .map_err(|_| format!("Foreman cannot read {}. Install it again from Metorite.", file.display()))?;
    let get = |k: &str| v.get(k).and_then(|x| x.as_str()).map(PathBuf::from).filter(|p| p.is_absolute());
    match (get("node"), get("foreman")) {
        (Some(node), Some(foreman)) => Ok(Place { node, foreman }),
        _ => Err(format!("Foreman cannot read {}. Install it again from Metorite.", file.display())),
    }
}

/// The current folder of this app and of its children. Windows renames no folder that is the current folder of a process,
/// so none of them may stay in the folder of Foreman: an update could not go back then (metorite_forge.md §22.5, U24).
pub fn outside() -> PathBuf {
    let home = std::env::var_os(if cfg!(windows) { "USERPROFILE" } else { "HOME" }).map(PathBuf::from);
    home.filter(|p| p.is_absolute() && p.is_dir()).unwrap_or_else(std::env::temp_dir)
}

/// The one program that this app starts. It gets the environment of the app unchanged, so the engine still sees that an
/// agent started the app, and it refuses.
fn foreman(place: &Place) -> Command {
    let mut cmd = Command::new(&place.node);
    cmd.arg(&place.foreman).current_dir(outside());
    #[cfg(windows)]
    {
        use std::os::windows::process::CommandExt;
        cmd.creation_flags(0x0800_0000); // CREATE_NO_WINDOW
    }
    cmd
}

/// Read all of a stream on its own thread, so a full pipe never holds the child.
fn drain(from: Option<impl Read + Send + 'static>) -> std::thread::JoinHandle<String> {
    std::thread::spawn(move || {
        let mut bytes = Vec::new();
        if let Some(mut f) = from {
            let _ = f.read_to_end(&mut bytes);
        }
        String::from_utf8_lossy(&bytes).into_owned()
    })
}

/// Run one command of the engine to its end, and give its JSON answer or its one sentence of error.
/// `folder` is the path that the person picked in the system dialog. It stands after `--`, so it never reads as an option.
pub fn once(place: &Place, words: &[&str], folder: Option<&Path>, limit: Duration) -> Result<serde_json::Value, String> {
    let mut cmd = foreman(place);
    cmd.args(words).arg("--json");
    if let Some(f) = folder {
        cmd.arg("--").arg(f);
    }
    let silent = || "Foreman gave no answer, so it is not known if the change is there. Look at the Foreman window, then try again.".to_string();
    let mut child = cmd.stdin(Stdio::null()).stdout(Stdio::piped()).stderr(Stdio::piped()).spawn().map_err(|_| format!("Foreman could not start with {}. Install Foreman again from Metorite.", place.node.display()))?;
    let (out, _err) = (drain(child.stdout.take()), drain(child.stderr.take()));
    let end = Instant::now() + limit;
    let status = loop {
        match child.try_wait() {
            Ok(Some(s)) => break s,
            Ok(None) if Instant::now() < end => std::thread::sleep(Duration::from_millis(50)),
            _ => {
                let _ = child.kill();
                let _ = child.wait();
                return Err(silent());
            }
        }
    };
    let text = out.join().unwrap_or_default();
    let v: Option<serde_json::Value> = text.lines().rev().find_map(|l| serde_json::from_str(l).ok());
    let error = v.as_ref().and_then(|v| v.get("error")).and_then(|e| e.as_str()).map(String::from);
    match (error, v) {
        (Some(e), _) => Err(e),
        (None, Some(v)) if status.success() => Ok(v),
        _ => Err(silent()),
    }
}

#[derive(Default)]
pub struct Engine {
    child: Mutex<Option<(Child, ChildStdin)>>,
}

impl Engine {
    /// Start the child and give each line to `on_line`. Returns when the child ends, and says if it wrote a line.
    pub fn run(&self, place: &Place, mut on_line: impl FnMut(Said)) -> std::io::Result<bool> {
        let mut child = foreman(place).arg("follow").stdin(Stdio::piped()).stdout(Stdio::piped()).stderr(Stdio::null()).spawn()?;
        let (Some(input), Some(out)) = (child.stdin.take(), child.stdout.take()) else { return Ok(false) };
        *self.child.lock().unwrap() = Some((child, input));
        let mut spoke = false;
        for line in BufReader::new(out).lines() {
            let Ok(line) = line else { break };
            if let Some(said) = parse(&line) {
                spoke = true;
                on_line(said);
            }
        }
        if let Some((mut child, input)) = self.child.lock().unwrap().take() {
            drop(input);
            let _ = child.wait();
        }
        Ok(spoke)
    }

    /// Send one word. False when no child runs.
    pub fn say(&self, word: &str) -> bool {
        match self.child.lock().unwrap().as_mut() {
            Some((_, input)) => writeln!(input, "{word}").and_then(|_| input.flush()).is_ok(),
            None => false,
        }
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn a_child_works_outside_the_program() {
        let place = Place { node: "node".into(), foreman: "foreman.mjs".into() };
        let at = foreman(&place).get_current_dir().map(PathBuf::from).unwrap();
        assert!(at.is_absolute() && at.is_dir());
        assert_eq!(at, outside());
    }

    #[test]
    fn a_line_of_the_engine() {
        assert_eq!(
            parse(r#"{"type":"tray","tray":"ask","line":"1 agent waits","paused":false,"running":1,"screen":7}"#),
            Some(Said::Tray { tray: Tray::Ask, line: "1 agent waits".into(), paused: false, screen: 7, app: None })
        );
        let Some(Said::Tray { app, .. }) = parse(r#"{"type":"tray","tray":"ready","app":"0.2.0"}"#) else { panic!() };
        assert_eq!(app.as_deref(), Some("0.2.0"));
        let url = String::from("http://127.0.0.1:1/?c=x");
        assert_eq!(parse(r#"{"type":"open","url":"http://127.0.0.1:1/?c=x"}"#), Some(Said::Open { url: url.clone(), screen: 0 }));
        assert_eq!(parse(r#"{"type":"open","url":"http://127.0.0.1:1/?c=x","screen":7}"#), Some(Said::Open { url, screen: 7 }));
        assert_eq!(parse(r#"{"type":"open","error":"No."}"#), Some(Said::OpenFailed("No.".into())));
        assert_eq!(parse(r#"{"type":"quit"}"#), Some(Said::Quit));
        for bad in ["", "text", "{}", r#"{"type":"run","cmd":"x"}"#] {
            assert_eq!(parse(bad), None);
        }
    }

    #[test]
    fn the_engine_must_have_a_full_path() {
        let dir = std::env::temp_dir().join(format!("foreman-app-test-{}", std::process::id()));
        std::fs::create_dir_all(&dir).unwrap();
        let none = |_: &str| None;
        assert!(place(&dir, none).is_err());
        std::fs::write(dir.join("engine.json"), r#"{"node":"node","foreman":"foreman.mjs"}"#).unwrap();
        assert!(place(&dir, none).is_err(), "a bare name could start another program");
        let (n, f) = (dir.join("node.exe"), dir.join("foreman.mjs"));
        std::fs::write(dir.join("engine.json"), serde_json::json!({"node": n, "foreman": f}).to_string()).unwrap();
        assert_eq!(place(&dir, none), Ok(Place { node: n, foreman: f }));
        std::fs::remove_dir_all(&dir).unwrap();
    }
}
