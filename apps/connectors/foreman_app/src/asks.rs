//! What happens after a button of the page asks (metorite_forge.md §22.3, APP-3a and APP-3b).
//!
//! An add-on frame or a script can ask too, so an ask is never a decision. Each act needs a press in a dialog of the system.
//! In each dialog the first button changes nothing: Enter presses it, and Escape and the X never give the text of another one.

use std::path::Path;
use std::sync::atomic::{AtomicBool, Ordering};
use std::sync::Mutex;
use std::time::{Duration, Instant};

use rfd::{FileDialog, MessageButtons, MessageDialog, MessageDialogResult, MessageLevel};
use tauri::{AppHandle, Manager, Url, WebviewWindow};

use crate::engine::{once, Place};
use crate::gate::Ask;
use crate::{browser, renew, App, NAME, WINDOW};

const LIMIT: Duration = Duration::from_secs(180);
/// The save of a connection. An end in the middle leaves a saved sign-in, a full clipboard and no answer. So this is more than
/// the sum of the limits of its parts, and that sum is 800 seconds:
/// - the clipboard, read and emptied: 2 x 10
/// - the two saved tokens that open and the two new ones that are sealed: 4 x 30
/// - the two looks for work, which can ask Windows for the start time of a process: 2 x 15
/// - the lock of the store: 30
/// - Metorite: 5 readers (two saved tokens, two new ones, the project), 6 calls each when it ends a session one time: 30 x 20
const SAVE_LIMIT: Duration = Duration::from_secs(900);
const REST: Duration = Duration::from_secs(3); // The page holds its button for the same time.
/// The second press of a double click must not land on a button of the new dialog.
const SETTLE: Duration = Duration::from_millis(600);
const NO: &str = "Cancel";
const FILES: &str = "Edit files only";
const COMMANDS: &str = "Edit files and run commands";
/// The page of Metorite that gives a setup code: `appAgentsUrl()` of `connection.mjs`. No word of the page or the engine changes it.
const AGENTS: &str = "https://app.metorite.com/integrations?view=agents";

/// One ask at a time, and a rest after a "no". An ask in the rest waits for its end, because a person can press again at once.
#[derive(Default)]
pub struct Asks {
    open: AtomicBool,
    rest: Mutex<Option<Instant>>,
}

impl Asks {
    /// A dialog of an ask is on the screen, or its act runs.
    pub fn is_open(&self) -> bool {
        self.open.load(Ordering::SeqCst)
    }

    fn begin(&self) -> bool {
        !self.open.swap(true, Ordering::SeqCst)
    }

    fn wait(&self) -> Duration {
        self.rest.lock().unwrap().map_or(Duration::ZERO, |t| t.saturating_duration_since(Instant::now()))
    }

    fn end(&self, said_no: bool) {
        if said_no {
            *self.rest.lock().unwrap() = Some(Instant::now() + REST);
        }
        self.open.store(false, Ordering::SeqCst);
    }
}

/// How one ask ended.
enum End {
    Done,
    No,
    Failed(String),
}

/// This runs in the navigation event of the window, so all of the work goes to its own thread.
pub fn asked(app: &AppHandle, what: Ask) {
    let app = app.clone();
    std::thread::spawn(move || {
        let s = app.state::<App>();
        // A person who presses a button has the window in front. An ask from a window behind is not a press.
        let Some(w) = app.get_webview_window(WINDOW).filter(in_front) else { return };
        let Some(place) = s.place.lock().unwrap().clone() else { return };
        if !s.asks.begin() {
            return;
        }
        // The person can close the window while the engine works. A new version waits for this end then.
        let end_ask = |said_no| {
            s.asks.end(said_no);
            renew(&app);
        };
        std::thread::sleep(s.asks.wait());
        if !in_front(&w) {
            return end_ask(false);
        }
        let end = match what {
            Ask::Folder => folder(&w, &place),
            Ask::FolderRemove => folder_remove(&w, &place),
            Ask::Resume => resume(&w, &s),
            Ask::Service => service(&w, &place),
            Ask::Update => update(&w, &place),
            Ask::Connect => connect(&w, &place),
        };
        if let End::Failed(why) = &end {
            dialog(&w, MessageLevel::Error, NAME, why, MessageButtons::Ok);
        }
        end_ask(matches!(end, End::No));
    });
}

/// `is_focused` reads false while the page inside the window has the keyboard, so Windows itself must say it.
#[cfg(windows)]
fn in_front(w: &WebviewWindow) -> bool {
    #[link(name = "user32")]
    extern "system" {
        fn GetForegroundWindow() -> *mut std::ffi::c_void;
    }
    // SAFETY: the call takes nothing, and it changes nothing. The handle is only compared.
    w.hwnd().is_ok_and(|h| h.0 == unsafe { GetForegroundWindow() })
}

#[cfg(not(windows))]
fn in_front(w: &WebviewWindow) -> bool {
    w.is_focused().unwrap_or(false)
}

fn dialog(w: &WebviewWindow, level: MessageLevel, title: &str, text: &str, buttons: MessageButtons) -> MessageDialogResult {
    std::thread::sleep(SETTLE);
    MessageDialog::new().set_parent(w).set_level(level).set_title(title).set_description(text).set_buttons(buttons).show()
}

fn pick(w: &WebviewWindow, title: &str) -> Option<std::path::PathBuf> {
    std::thread::sleep(SETTLE);
    FileDialog::new().set_parent(w).set_title(title).pick_folder()
}

/// True only for the exact text of the second button.
fn yes(r: &MessageDialogResult, act: &str) -> bool {
    matches!(r, MessageDialogResult::Custom(t) if t == act)
}

fn agree(w: &WebviewWindow, title: &str, text: &str, act: &str) -> bool {
    yes(&dialog(w, MessageLevel::Info, title, text, MessageButtons::OkCancelCustom(NO.into(), act.into())), act)
}

fn run(place: &Place, words: &[&str], folder: Option<&Path>) -> End {
    match once(place, words, folder, LIMIT) {
        Ok(_) => End::Done,
        Err(e) => End::Failed(e),
    }
}

const UNREAD: &str = "Foreman could not read its own answer. Install Foreman again from Metorite.";

/// The right that a button gives. Any other answer gives none.
fn right(r: &MessageDialogResult) -> Option<&'static str> {
    if yes(r, FILES) {
        Some("--files-only")
    } else if yes(r, COMMANDS) {
        Some("--commands")
    } else {
        None
    }
}

/// What stays open when a folder is not in the list, because of a folder above it, or because of the project of a copy.
fn above(plan: &serde_json::Value) -> Option<String> {
    let up = plan["above"]["folder"].as_str()?;
    let commands = if plan["above"]["commands"] == true { ", and they may run commands there" } else { "" };
    Some(format!("Agents can still work there{commands}, because this folder is in the list:\n{up}"))
}

/// The folders of the list inside this one, with their right.
fn inside(plan: &serde_json::Value) -> Option<String> {
    let all = plan["inside"].as_array().filter(|a| !a.is_empty())?;
    let mut lines: Vec<String> = all
        .iter()
        .take(5)
        .map(|x| format!("{}{}", x["folder"].as_str().unwrap_or("?"), if x["commands"] == true { " (agents may run commands)" } else { "" }))
        .collect();
    if all.len() > 5 {
        lines.push(format!("and {} more", all.len() - 5));
    }
    Some(lines.join("\n"))
}

/// They stay in the list when this folder goes.
fn left(plan: &serde_json::Value) -> Option<String> {
    inside(plan).map(|t| format!("Agents can still work in these folders inside it. To stop that, take each one away:\n{t}"))
}

fn folder(w: &WebviewWindow, place: &Place) -> End {
    let Some(picked) = pick(w, "Choose the folder of one project") else { return End::No };
    // The engine checks the folder and reads the name of the project. It changes nothing yet.
    let plan = match once(place, &["allow", "--project", "saved", "--plan"], Some(&picked), LIMIT) {
        Ok(v) => v,
        Err(e) => return End::Failed(e),
    };
    let text = |v: &serde_json::Value| v.as_str().map(String::from);
    let (Some(real), Some(label), Some(id), Some(name)) = (text(&plan["folder"]), text(&plan["label"]), text(&plan["project"]["id"]), text(&plan["project"]["name"])) else {
        return End::Failed(UNREAD.into());
    };
    let now = if plan["commands"] == true { "\n\nNow, agents may also run commands there." } else { "" };
    let own = inside(&plan).map_or(String::new(), |t| format!("\n\nThese folders inside it are in the list too, and each one keeps its own right:\n{t}"));
    let r = dialog(
        w,
        MessageLevel::Info,
        "Let agents work in this folder?",
        &format!("Folder: {real}\nProject in Metorite: {name}\nName of the folder in Metorite: {label}\n\nAgents that start from this project can work in this folder.{now}{own}"),
        MessageButtons::YesNoCancelCustom(NO.into(), FILES.into(), COMMANDS.into()),
    );
    let Some(right) = right(&r) else { return End::No };
    // The folder, the project and the label of the dialog. With `--exact`, a link in place of the folder changes nothing.
    run(place, &["allow", &format!("--project={id}"), &format!("--label={label}"), "--exact", right], Some(Path::new(&real)))
}

fn folder_remove(w: &WebviewWindow, place: &Place) -> End {
    let Some(picked) = pick(w, "Choose the folder to take away from agents") else { return End::No };
    let plan = match once(place, &["disallow", "--plan"], Some(&picked), LIMIT) {
        Ok(v) => v,
        Err(e) => return End::Failed(e),
    };
    let Some(real) = plan["folder"].as_str() else { return End::Failed(UNREAD.into()) };
    let up = above(&plan);
    if plan["listed"] != true {
        let why = up.map_or("Agents cannot work in this folder itself.".into(), |t| format!("{t}\n\nTo stop that, take that folder away."));
        let more = left(&plan).map_or(String::new(), |t| format!("\n\n{t}"));
        return End::Failed(format!("This folder is not in the list, so nothing changed:\n{real}\n\n{why}{more}"));
    }
    let first = up.unwrap_or("No new agent works in this folder. An agent that works there now goes on to its end.".into());
    let after = [Some(first), left(&plan)].into_iter().flatten().collect::<Vec<_>>().join("\n\n");
    if !agree(w, "Take this folder away from agents?", &format!("Folder: {real}\n\n{after}\n\nYour files stay."), "Take it away") {
        return End::No;
    }
    run(place, &["disallow", "--exact"], Some(Path::new(real)))
}

fn resume(w: &WebviewWindow, s: &App) -> End {
    if !agree(w, "Take new agents?", "New agents can start on this PC again, when a person asks for one in Metorite. A request that waits there can start now.", "Take new agents") {
        return End::No;
    }
    if s.engine.say("resume") {
        End::Done
    } else {
        End::Failed("Foreman does not answer now. Try again in a minute.".into())
    }
}

fn service(w: &WebviewWindow, place: &Place) -> End {
    let text = "Foreman looks for new work from now on, and each time that you sign in to this PC. It shows no window for this.";
    if !agree(w, "Start Foreman at sign-in?", text, "Start at sign-in") {
        return End::No;
    }
    match once(place, &["service", "install"], None, LIMIT) {
        Ok(v) if v["running"] == true => End::Done,
        Ok(_) => End::Failed("Foreman will start when you sign in, but it did not start now. Look at the Foreman window in a minute.".into()),
        Err(e) => End::Failed(e),
    }
}

/// The engine only saves the wish. The Foreman service checks the new version, and it puts it in its place later.
fn update(w: &WebviewWindow, place: &Place) -> End {
    let text = "Foreman looks for a new version in Metorite and checks its signature.\n\nIt stops no agent. The new version goes in when no agent works on this PC. New agents then wait some minutes, until it has a proof. Without a proof, the version of now comes back.";
    if !agree(w, "Update Foreman now?", text, "Update now") {
        return End::No;
    }
    run(place, &["update", "--now"], None)
}

/// The question of B19 and B21, and the check that holds it (B22). None when the plan is not complete.
fn who(plan: &serde_json::Value) -> Option<(String, &str)> {
    let text = |v: &'_ serde_json::Value| v.as_str().filter(|t| !t.is_empty()).map(String::from);
    let (email, machine, project) = (text(&plan["email"])?, text(&plan["machine"])?, text(&plan["project"]["name"])?);
    let check = plan["check"].as_str().filter(|c| c.len() == 64 && c.bytes().all(|b| matches!(b, b'0'..=b'9' | b'a'..=b'f')))?;
    let other = if plan["otherOrganization"].as_bool()? {
        "\n\nThis is another organization than before. The folders that you chose before do not count there, so choose your folders again."
    } else {
        ""
    };
    Some((format!("Person: {email}\nMachine: {machine}\nProject in Metorite: {project}\n\nAgents on this PC then work for this person. If this is not you, press Cancel.{other}\n\nIf you press Cancel, the code stays on the clipboard. Copy another text to remove it."), check))
}

/// The last dialog (B19). It never promises that no copy of the code is left.
fn connected(done: &serde_json::Value) -> String {
    let text = |k: &str| done[k].as_str().unwrap_or("?").to_string();
    let stays = if done["cleared"] == true { "" } else { "Foreman could not empty the clipboard, so the code can still be there. Copy another text now.\n\n" };
    format!("This PC is connected as {} on {}.\n\n{stays}Windows can keep a copy in its clipboard history. Press Windows+V and delete the code there.", text("email"), text("machine"))
}

/// An error leaves the clipboard as it was. One sentence of the engine says so itself.
fn failed(why: &str) -> End {
    if why.contains("still be on the clipboard") {
        return End::Failed(why.into());
    }
    End::Failed(format!("{why}\n\nIf you copied a code, it stays on the clipboard. Copy another text to remove it."))
}

/// This app never reads the clipboard, and it never gets the code. The engine does both, and it saves nothing before the last yes.
fn connect(w: &WebviewWindow, place: &Place) -> End {
    if !agree(w, "Connect this PC to Metorite?", "Foreman opens Metorite in your browser. You copy a setup code there. Foreman asks you again before it saves anything.", "Open Metorite") {
        return End::No;
    }
    match Url::parse(AGENTS) {
        Ok(u) => browser(&u),
        Err(_) => return End::Failed(UNREAD.into()),
    }
    if !agree(w, "Copy the setup code", "In Metorite, press Set up a machine, then press Copy beside the code. Then come back here.", "I copied the code") {
        return End::No;
    }
    let plan = match once(place, &["connect", "--clipboard", "--plan"], None, LIMIT) {
        Ok(v) => v,
        Err(e) => return failed(&e),
    };
    let Some((question, check)) = who(&plan) else { return failed(UNREAD) };
    if !agree(w, "Connect this PC?", &question, "Connect this PC") {
        return End::No;
    }
    match once(place, &["connect", "--clipboard", &format!("--who={check}")], None, SAVE_LIMIT) {
        Ok(done) => {
            dialog(w, MessageLevel::Info, "This PC is connected", &connected(&done), MessageButtons::Ok);
            End::Done
        }
        Err(e) => failed(&e),
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn one_dialog_at_a_time_and_a_rest_after_a_no() {
        let a = Asks::default();
        assert!(!a.is_open() && a.begin() && a.is_open());
        assert!(!a.begin(), "a second ask while a dialog is open");
        a.end(false);
        assert_eq!(a.wait(), Duration::ZERO, "a yes needs no rest");
        assert!(a.begin());
        a.end(true);
        assert!(a.wait() > REST - Duration::from_secs(1), "a no gives a rest");
        assert!(a.begin() && !a.begin(), "one ask waits for the end of the rest, and no second one");
        a.end(false);
        assert!(a.wait() > Duration::ZERO, "an ask that ends early keeps the rest");
        *a.rest.lock().unwrap() = Some(Instant::now());
        assert_eq!(a.wait(), Duration::ZERO, "the rest ends");
    }

    #[test]
    fn each_button_gives_its_own_right() {
        let pressed = |t: &str| right(&MessageDialogResult::Custom(t.into()));
        assert_eq!(pressed("Edit files only"), Some("--files-only"));
        assert_eq!(pressed("Edit files and run commands"), Some("--commands"));
        assert_eq!(pressed("Cancel"), None);
        assert_eq!(right(&MessageDialogResult::Cancel), None);
    }

    #[test]
    fn a_folder_above_is_named() {
        let plan = |c: bool| serde_json::json!({ "above": { "folder": "C:\\code", "commands": c } });
        assert!(above(&plan(false)).is_some_and(|t| t.contains("C:\\code") && !t.contains("commands")));
        assert!(above(&plan(true)).is_some_and(|t| t.contains("run commands")));
        assert_eq!(above(&serde_json::json!({ "above": null })), None);
    }

    #[test]
    fn the_folders_inside_are_named() {
        let plan = |n: usize| serde_json::json!({ "inside": (0..n).map(|i| serde_json::json!({ "folder": format!("C:\\code\\p{i}"), "commands": i == 0 })).collect::<Vec<_>>() });
        assert_eq!(inside(&plan(0)), None);
        assert_eq!(inside(&serde_json::json!({})), None);
        let two = inside(&plan(2)).unwrap();
        assert!(two.contains("C:\\code\\p0 (agents may run commands)\nC:\\code\\p1") && !two.contains("more"));
        let many = inside(&plan(7)).unwrap();
        assert!(many.ends_with("and 2 more") && !many.contains("p5"));
    }

    #[test]
    fn the_question_names_the_person_and_holds_a_check() {
        let plan = |check: &str, other: bool| serde_json::json!({ "email": "me@example.invalid", "machine": "My PC", "project": { "id": "x", "name": "Website" }, "otherOrganization": other, "check": check });
        let good = "0a".repeat(32);
        let (same, other) = (plan(&good, false), plan(&good, true));
        let (text, check) = who(&same).unwrap();
        assert_eq!(check, good);
        assert!(["me@example.invalid", "My PC", "Website"].iter().all(|t| text.contains(t)) && !text.contains("organization"));
        assert!(text.ends_with("If you press Cancel, the code stays on the clipboard. Copy another text to remove it."));
        assert!(who(&other).unwrap().0.contains("another organization than before. The folders that you chose before do not count there"));
        for bad in ["", "0a", &"0A".repeat(32), &format!("{}\n", "0a".repeat(32)), &"g".repeat(64)] {
            assert_eq!(who(&plan(bad, false)), None, "{bad}");
        }
        for key in ["email", "machine", "project", "otherOrganization", "check"] {
            let mut p = plan(&good, false);
            p[key] = serde_json::Value::Null;
            assert_eq!(who(&p), None, "{key}");
        }
    }

    #[test]
    fn an_error_says_one_time_that_the_code_stays() {
        let text = |why: &str| match failed(why) {
            End::Failed(t) => t,
            _ => panic!(),
        };
        assert_eq!(text("No."), "No.\n\nIf you copied a code, it stays on the clipboard. Copy another text to remove it.");
        let own = "The setup code can still be on the clipboard. Copy another text to remove it.";
        assert_eq!(text(own), own);
    }

    #[test]
    fn the_last_dialog_names_the_history_always_and_a_code_that_stays() {
        let done = |cleared: serde_json::Value| connected(&serde_json::json!({ "email": "me@example.invalid", "machine": "My PC", "cleared": cleared }));
        for c in [serde_json::json!(true), serde_json::json!(false), serde_json::Value::Null] {
            let text = done(c.clone());
            assert!(text.contains("me@example.invalid on My PC") && text.contains("Windows can keep a copy in its clipboard history. Press Windows+V and delete the code there."));
            assert_eq!(text.contains("could not empty"), c != true);
        }
    }

    #[test]
    fn only_the_text_of_the_act_is_a_yes() {
        assert!(yes(&MessageDialogResult::Custom(FILES.into()), FILES));
        for r in [MessageDialogResult::Ok, MessageDialogResult::Yes, MessageDialogResult::Cancel, MessageDialogResult::No, MessageDialogResult::Custom(NO.into()), MessageDialogResult::Custom(COMMANDS.into())] {
            assert!(!yes(&r, FILES), "{r:?}");
        }
    }
}
