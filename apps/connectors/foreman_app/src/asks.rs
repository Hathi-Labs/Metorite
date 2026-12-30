//! What happens after a button of the page asks (metorite_forge.md §21.3, APP-3a).
//!
//! An add-on frame or a script can ask too, so an ask is never a decision. Each act needs a press in a dialog of the system.
//! In each dialog the first button changes nothing: Enter presses it, and Escape and the X never give the text of another one.

use std::path::Path;
use std::sync::atomic::{AtomicBool, Ordering};
use std::sync::Mutex;
use std::time::{Duration, Instant};

use rfd::{FileDialog, MessageButtons, MessageDialog, MessageDialogResult, MessageLevel};
use tauri::{AppHandle, Manager, WebviewWindow};

use crate::engine::{once, Place};
use crate::gate::Ask;
use crate::{App, NAME, WINDOW};

const LIMIT: Duration = Duration::from_secs(180);
const REST: Duration = Duration::from_secs(5); // The page holds its button for the same time.
const NO: &str = "Cancel";
const FILES: &str = "Edit files only";
const COMMANDS: &str = "Edit files and run commands";

/// One dialog at a time, and a rest after a "no".
#[derive(Default)]
pub struct Asks {
    open: AtomicBool,
    rest: Mutex<Option<Instant>>,
}

impl Asks {
    fn begin(&self) -> bool {
        if self.rest.lock().unwrap().is_some_and(|t| Instant::now() < t) {
            return false;
        }
        !self.open.swap(true, Ordering::SeqCst)
    }

    fn end(&self, said_no: bool) {
        *self.rest.lock().unwrap() = said_no.then(|| Instant::now() + REST);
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
        let end = match what {
            Ask::Folder => folder(&w, &place),
            Ask::FolderRemove => folder_remove(&w, &place),
            Ask::Resume => resume(&w, &s),
            Ask::Service => service(&w, &place),
        };
        if let End::Failed(why) = &end {
            dialog(&w, MessageLevel::Error, NAME, why, MessageButtons::Ok);
        }
        s.asks.end(matches!(end, End::No));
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
    MessageDialog::new().set_parent(w).set_level(level).set_title(title).set_description(text).set_buttons(buttons).show()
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

fn folder(w: &WebviewWindow, place: &Place) -> End {
    let Some(picked) = FileDialog::new().set_parent(w).set_title("Choose the folder of one project").pick_folder() else { return End::No };
    // The engine checks the folder and reads the name of the project. It changes nothing yet.
    let plan = match once(place, &["allow", "--project", "saved", "--plan"], Some(&picked), LIMIT) {
        Ok(v) => v,
        Err(e) => return End::Failed(e),
    };
    let text = |v: &serde_json::Value| v.as_str().map(String::from);
    let (Some(real), Some(label), Some(id), Some(name)) = (text(&plan["folder"]), text(&plan["label"]), text(&plan["project"]["id"]), text(&plan["project"]["name"])) else {
        return End::Failed("Foreman could not read its own answer. Install Foreman again from Metorite.".into());
    };
    let now = if plan["commands"] == true { "\n\nNow, agents may also run commands there." } else { "" };
    let r = dialog(
        w,
        MessageLevel::Info,
        "Let agents work in this folder?",
        &format!("Folder: {real}\nProject in Metorite: {name}\n\nAgents that start from this project can work in this folder.{now}"),
        MessageButtons::YesNoCancelCustom(NO.into(), FILES.into(), COMMANDS.into()),
    );
    let right = if yes(&r, FILES) {
        "--files-only"
    } else if yes(&r, COMMANDS) {
        "--commands"
    } else {
        return End::No;
    };
    // The project and the label of the dialog, so a change in the meantime never changes what the person chose.
    run(place, &["allow", &format!("--project={id}"), &format!("--label={label}"), right], Some(Path::new(&real)))
}

fn folder_remove(w: &WebviewWindow, place: &Place) -> End {
    let Some(picked) = FileDialog::new().set_parent(w).set_title("Choose the folder to take away from agents").pick_folder() else { return End::No };
    let text = format!("Folder: {}\n\nNo new agent works there. An agent that works there now goes on to its end. Your files stay.", picked.display());
    if !agree(w, "Take this folder away from agents?", &text, "Take it away") {
        return End::No;
    }
    match once(place, &["disallow"], Some(&picked), LIMIT) {
        Ok(v) if v["removed"] == true => End::Done,
        Ok(_) => End::Failed("Agents could not work in that folder before, so nothing changed. The window shows each folder of the list.".into()),
        Err(e) => End::Failed(e),
    }
}

fn resume(w: &WebviewWindow, s: &App) -> End {
    if !agree(w, "Take new agents?", "New agents can start on this PC again, when a person asks for one in Metorite.", "Take new agents") {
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
    run(place, &["service", "install"], None)
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn one_dialog_at_a_time_and_a_rest_after_a_no() {
        let a = Asks::default();
        assert!(a.begin());
        assert!(!a.begin(), "a second ask while a dialog is open");
        a.end(false);
        assert!(a.begin(), "a yes needs no rest");
        a.end(true);
        assert!(!a.begin(), "a no gives a rest");
        *a.rest.lock().unwrap() = Some(Instant::now());
        assert!(a.begin(), "the rest ends");
    }

    #[test]
    fn only_the_text_of_the_act_is_a_yes() {
        assert!(yes(&MessageDialogResult::Custom(FILES.into()), FILES));
        for r in [MessageDialogResult::Ok, MessageDialogResult::Yes, MessageDialogResult::Cancel, MessageDialogResult::No, MessageDialogResult::Custom(NO.into()), MessageDialogResult::Custom(COMMANDS.into())] {
            assert!(!yes(&r, FILES), "{r:?}");
        }
    }
}
