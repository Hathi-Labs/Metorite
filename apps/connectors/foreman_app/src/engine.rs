//! The line to the engine: one child, `foreman follow`. This file holds no rule and shows nothing.

use std::io::{BufRead, BufReader, Write};
use std::path::{Path, PathBuf};
use std::process::{Child, ChildStdin, Command, Stdio};
use std::sync::Mutex;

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
    Tray { tray: Tray, line: String, paused: bool },
    Open(String),
    OpenFailed(String),
}

/// Read one line. A line that this app does not know changes nothing.
pub fn parse(line: &str) -> Option<Said> {
    let v: serde_json::Value = serde_json::from_str(line).ok()?;
    let text = |k: &str| v.get(k).and_then(|x| x.as_str());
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
        }),
        "open" => Some(match (text("url"), text("error")) {
            (Some(u), _) => Said::Open(u.to_string()),
            (None, e) => Said::OpenFailed(e.unwrap_or("The screen did not open.").to_string()),
        }),
        _ => None,
    }
}

/// Where the engine is: the Node program, and `foreman.mjs`.
#[derive(Clone, Debug, PartialEq, Eq)]
pub struct Place {
    pub node: PathBuf,
    pub foreman: PathBuf,
}

/// The installer writes `engine.json` beside this app. A developer sets two variables.
pub fn place(dir: &Path, env: impl Fn(&str) -> Option<String>) -> Result<Place, String> {
    if let Some(f) = env("FOREMAN_PROGRAM") {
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

#[derive(Default)]
pub struct Engine {
    child: Mutex<Option<(Child, ChildStdin)>>,
}

impl Engine {
    /// Start the child and give each line to `on_line`. Returns when the child ends.
    pub fn run(&self, place: &Place, mut on_line: impl FnMut(Said)) -> std::io::Result<()> {
        let mut cmd = Command::new(&place.node);
        cmd.arg(&place.foreman).arg("follow").stdin(Stdio::piped()).stdout(Stdio::piped()).stderr(Stdio::null());
        #[cfg(windows)]
        {
            use std::os::windows::process::CommandExt;
            cmd.creation_flags(0x0800_0000); // CREATE_NO_WINDOW
        }
        let mut child = cmd.spawn()?;
        let (Some(input), Some(out)) = (child.stdin.take(), child.stdout.take()) else { return Ok(()) };
        *self.child.lock().unwrap() = Some((child, input));
        for line in BufReader::new(out).lines() {
            let Ok(line) = line else { break };
            if let Some(said) = parse(&line) {
                on_line(said);
            }
        }
        if let Some((mut child, input)) = self.child.lock().unwrap().take() {
            drop(input);
            let _ = child.wait();
        }
        Ok(())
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
    fn a_line_of_the_engine() {
        assert_eq!(
            parse(r#"{"type":"tray","tray":"ask","line":"1 agent waits","paused":false,"running":1}"#),
            Some(Said::Tray { tray: Tray::Ask, line: "1 agent waits".into(), paused: false })
        );
        assert_eq!(parse(r#"{"type":"open","url":"http://127.0.0.1:1/?c=x"}"#), Some(Said::Open("http://127.0.0.1:1/?c=x".into())));
        assert_eq!(parse(r#"{"type":"open","error":"No."}"#), Some(Said::OpenFailed("No.".into())));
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
