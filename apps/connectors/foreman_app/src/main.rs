//! The Foreman app: one window and one tray icon (metorite_forge.md §22.2 and §22.4).
//!
//! The engine is the Node program `foreman`. This app shows its screen. The page gets no access to this app: there is no
//! command here and no capability, and each address goes through `gate`. After an update of Foreman, this app starts itself
//! again when its window is closed (§22.5, U26).
#![cfg_attr(not(debug_assertions), windows_subsystem = "windows")]

mod asks;
mod engine;
mod gate;
mod wish;

use std::sync::atomic::{AtomicBool, AtomicU64, Ordering};
use std::sync::{Mutex, OnceLock};
use std::time::{Duration, Instant};

use asks::{asked, Asks};
use engine::{Engine, Place, Said, Tray};
use gate::{gate, is_engine, Go};
use rfd::{MessageButtons, MessageDialog, MessageDialogResult, MessageLevel};
use tauri::image::Image;
use tauri::menu::{Menu, MenuItem, PredefinedMenuItem};
use tauri::tray::{MouseButton, MouseButtonState, TrayIconBuilder, TrayIconEvent};
use tauri::webview::NewWindowResponse;
use tauri::{include_image, AppHandle, Manager, RunEvent, Url, WebviewUrl, WebviewWindowBuilder, WindowEvent, Wry};
use tauri_plugin_notification::NotificationExt;
use wish::{Show, Wish};

const NAME: &str = "Metorite Foreman";
const WINDOW: &str = "main";
const TRAY: &str = "tray";
/// The version of this app. The engine and the app of one release have the same one.
const OWN: &str = env!("CARGO_PKG_VERSION");
/// The app sets it before it starts itself again: the version that it wants. So it never does that two times for one version.
const RENEWED: &str = "FOREMAN_APP_RENEWED";
/// The dialogs of this file that are on the screen, such as "Quit Foreman?".
static TALKS: AtomicU64 = AtomicU64::new(0);
/// This app, for the end of the last dialog.
static HANDLE: OnceLock<AppHandle> = OnceLock::new();

struct App {
    engine: Engine,
    /// Where the engine is. None until the start found it.
    place: Mutex<Option<Place>>,
    asks: Asks,
    pause: MenuItem<Wry>,
    paused: AtomicBool,
    /// The person chose Quit, and the engine did not yet say that no new agent starts.
    quitting: AtomicBool,
    /// The number of confirmed Quits, so the limit of an old one ends with nothing.
    quits: AtomicU64,
    /// The app ends now. No new engine may start: it would take the pause of Quit back.
    ending: AtomicBool,
    /// The running screen, as the engine names it.
    screen: AtomicU64,
    /// Why no engine can run at all.
    broken: Mutex<Option<String>>,
    /// Who waits for the window, and if it is open.
    wish: Mutex<Wish>,
    told_close: AtomicBool,
    size: Mutex<Option<tauri::PhysicalSize<u32>>>,
    /// The version of the program in the folder, when it has a proof.
    proven: Mutex<Option<String>>,
    /// The version that a start of this kind wanted already.
    renewed: Option<String>,
}

/// Another version of the app is in the folder, and a start for it did not happen yet.
fn is_new(proven: Option<&str>, own: &str, renewed: Option<&str>) -> bool {
    proven.is_some_and(|v| v != own && Some(v) != renewed)
}

/// Start the app again from its own path, where the new version is now. It never closes a window or a dialog of a person.
/// Tauri ends this app first, so the new one finds no older app. That one shows no window.
fn renew(app: &AppHandle) {
    let s = app.state::<App>();
    let proven = s.proven.lock().unwrap().clone();
    let busy = s.wish.lock().unwrap().busy() || [&s.quitting, &s.ending].iter().any(|x| x.load(Ordering::SeqCst)) || s.asks.is_open() || TALKS.load(Ordering::SeqCst) > 0;
    if busy || app.get_webview_window(WINDOW).is_some() || !is_new(proven.as_deref(), OWN, s.renewed.as_deref()) {
        return;
    }
    let Some(version) = proven else { return };
    // With no program in the folder, a start would leave no app at all.
    if !std::env::current_exe().is_ok_and(|p| p.is_file()) || s.ending.swap(true, Ordering::SeqCst) {
        return;
    }
    std::env::set_var(RENEWED, version);
    app.request_restart();
}

fn picture(t: Tray) -> Image<'static> {
    match t {
        Tray::Ready => include_image!("icons/tray-ready.png"),
        Tray::Ask => include_image!("icons/tray-ask.png"),
        Tray::Problem => include_image!("icons/tray-problem.png"),
        Tray::Paused => include_image!("icons/tray-paused.png"),
    }
}

/// Show the window, and ask the engine for an address. The screen of an open window can be gone, and this starts it again.
fn open(app: &AppHandle) {
    if let Some(w) = app.get_webview_window(WINDOW) {
        let _ = w.unminimize();
        let _ = w.show();
        let _ = w.set_focus();
    }
    let s = app.state::<App>();
    if let Some(why) = s.broken.lock().unwrap().as_deref() {
        return trouble(why);
    }
    // The lock holds over the word, so the answer never comes before its question counts.
    s.wish.lock().unwrap().pressed(s.engine.say("open"));
}

fn browser(u: &Url) {
    let _ = tauri_plugin_opener::open_url(u.as_str(), None::<&str>);
}

/// Only `follow` calls this, and never the main thread: the build needs that thread.
fn window(app: &AppHandle, address: &str, screen: u64) {
    let s = app.state::<App>();
    // The lock ends with this line. Never hold it while the window is built: the X and a press need it on the main thread.
    let show = s.wish.lock().unwrap().opened(screen);
    // A window can go with no X, such as one that the system destroys. Then the wish still reads it as open.
    let lost = matches!(show, Show::Go | Show::Keep) && app.get_webview_window(WINDOW).is_none();
    let show = if lost { s.wish.lock().unwrap().gone() } else { show };
    if matches!(show, Show::Nothing | Show::Keep) {
        return;
    }
    let Some(home) = Url::parse(address).ok().filter(is_engine) else {
        if show == Show::Build {
            s.wish.lock().unwrap().not_built();
        }
        return trouble("Foreman gave an address that is not on this PC.");
    };
    // A new screen runs, and it does not know the open window. The new address signs the window in again.
    if show == Show::Go {
        if let Some(w) = app.get_webview_window(WINDOW) {
            let _ = w.navigate(home);
        }
        return;
    }
    // The window of an X can still be there for a moment, and the new one has the same name.
    let end = Instant::now() + Duration::from_secs(2);
    while app.get_webview_window(WINDOW).is_some() && Instant::now() < end {
        std::thread::sleep(Duration::from_millis(50));
    }
    let (a, b, me) = (home.clone(), home.clone(), app.clone());
    let mut w = WebviewWindowBuilder::new(app, WINDOW, WebviewUrl::External(home))
        .title("Foreman")
        .inner_size(1080.0, 720.0)
        .min_inner_size(390.0, 480.0)
        .user_agent("MetoriteForeman") // The page shows its buttons only here. This name gives no right.
        .on_navigation(move |to| match gate(&a, to) {
            Go::Here => true,
            Go::Browser => {
                browser(to);
                false
            }
            Go::Ask(what) => {
                asked(&me, what);
                false
            }
            Go::No => false,
        })
        .on_new_window(move |to, _| {
            if gate(&b, &to) == Go::Browser {
                browser(&to);
            }
            NewWindowResponse::Deny
        })
        .on_download(|_, _| false);
    // A second Foreman home, such as one of a test, keeps its own browser data.
    if let Some(home) = std::env::var_os("FOREMAN_HOME") {
        w = w.data_directory(std::path::PathBuf::from(home).join("app-window"));
    }
    match w.build() {
        Ok(w) => {
            if let Some(size) = *s.size.lock().unwrap() {
                let _ = w.set_size(size);
            }
            let _ = w.set_focus();
        }
        Err(e) => {
            s.wish.lock().unwrap().not_built();
            trouble(&format!("Windows could not open the window. {e}"));
        }
    }
}

/// Show one system dialog on its own thread, so that the engine line and the tray go on.
fn ask(level: MessageLevel, title: &str, text: &str, buttons: MessageButtons, then: impl FnOnce(MessageDialogResult) + Send + 'static) {
    let d = MessageDialog::new().set_level(level).set_title(title).set_description(text).set_buttons(buttons);
    TALKS.fetch_add(1, Ordering::SeqCst);
    std::thread::spawn(move || {
        then(d.show());
        // The line with a new version can come while a dialog is open, and it comes one time only.
        if TALKS.fetch_sub(1, Ordering::SeqCst) == 1 {
            if let Some(app) = HANDLE.get() {
                renew(app);
            }
        }
    });
}

fn trouble(text: &str) {
    ask(MessageLevel::Error, NAME, text, MessageButtons::Ok, |_| {});
}

/// Two named buttons. The first one changes nothing, because Enter presses it. Only the exact text of the second one acts.
fn yes_or_no(level: MessageLevel, title: &str, text: &str, yes: &'static str, no: &str, act: impl FnOnce() + Send + 'static) {
    ask(level, title, text, MessageButtons::OkCancelCustom(no.into(), yes.into()), move |r| {
        if r == MessageDialogResult::Custom(yes.into()) {
            act();
        }
    });
}

fn quit(app: &AppHandle) {
    let app = app.clone();
    yes_or_no(
        MessageLevel::Info,
        "Quit Foreman?",
        "The agents that work now go on to their end. No new agent starts on this PC until you open Foreman again.",
        "Quit Foreman",
        "Cancel",
        move || {
            let s = app.state::<App>();
            let turn = s.quits.fetch_add(1, Ordering::SeqCst) + 1;
            s.quitting.store(true, Ordering::SeqCst);
            if !s.engine.say("quit") {
                return not_paused(&app);
            }
            // `heard` ends the app when the engine answers. This is the limit.
            std::thread::sleep(Duration::from_secs(30));
            // The limit of an older Quit says nothing about this one.
            if s.quits.load(Ordering::SeqCst) == turn {
                not_paused(&app);
            }
        },
    );
}

/// The person chose Quit, and the engine did not turn new agents off. The app never ends on a promise that it did not keep.
fn not_paused(app: &AppHandle) {
    if !app.state::<App>().quitting.swap(false, Ordering::SeqCst) {
        return;
    }
    let app = app.clone();
    yes_or_no(
        MessageLevel::Warning,
        "Foreman could not pause",
        "New agents can still start on this PC. To stop them, keep Foreman open and try again in a minute.",
        "Quit anyway",
        "Keep it open",
        move || {
            // This dialog closes now. With no mark, the end of it could start the app again.
            app.state::<App>().ending.store(true, Ordering::SeqCst);
            app.exit(0);
        },
    );
}

fn heard(app: &AppHandle, said: Said) {
    let s = app.state::<App>();
    match said {
        Said::Tray { tray, line, paused, screen, app: version } => {
            let old = s.screen.swap(screen, Ordering::SeqCst);
            if screen != 0 && screen != old {
                s.wish.lock().unwrap().new_screen(|| s.engine.say("start"));
            }
            s.paused.store(paused, Ordering::SeqCst);
            let _ = s.pause.set_text(if paused { "Take new agents" } else { "Pause new agents" });
            let _ = s.pause.set_enabled(true);
            show(app, tray, &line);
            *s.proven.lock().unwrap() = version;
            renew(app);
        }
        // This is the thread of `follow`. On Windows, a window that an event handler of the main thread makes can hang.
        Said::Open { url, screen } => window(app, &url, screen),
        Said::OpenFailed(why) => {
            if s.wish.lock().unwrap().failed() {
                trouble(&why);
            }
        }
        Said::Quit => {
            // An answer after "Keep it open" ends only the engine. The next one takes the pause back at its start.
            if s.quitting.swap(false, Ordering::SeqCst) {
                s.ending.store(true, Ordering::SeqCst);
                app.exit(0);
            }
        }
    }
}

fn show(app: &AppHandle, tray: Tray, line: &str) {
    if let Some(t) = app.tray_by_id(TRAY) {
        let _ = t.set_icon(Some(picture(tray)));
        let _ = t.set_tooltip(Some(format!("Foreman\n{line}")));
    }
}

/// Keep one engine child. When it ends and nobody chose Quit, start it again, each time a little later.
fn follow(app: AppHandle, place: Place) {
    let mut wait = 1;
    loop {
        let s = app.state::<App>();
        let began = Instant::now();
        let first = AtomicBool::new(true);
        let r = s.engine.run(&place, |said| {
            // This block ends the lock of the wish: `heard` takes it again.
            {
                let mut wish = s.wish.lock().unwrap();
                if first.swap(false, Ordering::SeqCst) && wish.wanted() && !matches!(said, Said::Open { .. }) {
                    wish.asked(s.engine.say("start")); // the app asks, and no person: an install can have stopped the screen since
                }
            }
            heard(&app, said);
        });
        s.wish.lock().unwrap().ended();
        if s.ending.load(Ordering::SeqCst) {
            return;
        }
        not_paused(&app);
        let _ = s.pause.set_enabled(false);
        show(&app, Tray::Problem, "Foreman does not answer. It tries again.");
        // No line came: the program is not there, or it is broken. A person who waits for the window must hear it.
        if !matches!(r, Ok(true)) && s.wish.lock().unwrap().give_up() {
            trouble(&format!("Foreman could not start with {}. Install Foreman again from Metorite.", place.node.display()));
        }
        wait = if began.elapsed() > Duration::from_secs(60) { 1 } else { (wait * 2).min(60) };
        std::thread::sleep(Duration::from_secs(wait));
    }
}

fn main() {
    // The mark goes no further: the engine and its agents never get it.
    let renewed = std::env::var(RENEWED).ok();
    std::env::remove_var(RENEWED);
    // A start at sign-in and a start after an update show no window.
    let hidden = renewed.is_some() || std::env::args().any(|a| a == "--tray");
    let _ = std::env::set_current_dir(engine::outside());
    let built = tauri::Builder::default()
        .plugin(tauri_plugin_single_instance::init(|app, args, _| {
            if !args.iter().any(|a| a == "--tray") {
                open(app);
            }
        }))
        .plugin(tauri_plugin_notification::init())
        .setup(move |app| {
            let first = MenuItem::with_id(app, "open", "Open Foreman", true, None::<&str>)?;
            let pause = MenuItem::with_id(app, "pause", "Pause new agents", false, None::<&str>)?;
            let last = MenuItem::with_id(app, "quit", "Quit Foreman", true, None::<&str>)?;
            let menu = Menu::with_items(app, &[&first, &pause, &PredefinedMenuItem::separator(app)?, &last])?;
            app.manage(App {
                engine: Engine::default(),
                place: Mutex::new(None),
                asks: Asks::default(),
                pause,
                paused: AtomicBool::new(false),
                quitting: AtomicBool::new(false),
                quits: AtomicU64::new(0),
                ending: AtomicBool::new(false),
                screen: AtomicU64::new(0),
                broken: Mutex::new(None),
                wish: Mutex::new(Wish::new(!hidden)),
                told_close: AtomicBool::new(false),
                size: Mutex::new(None),
                proven: Mutex::new(None),
                renewed: renewed.clone(),
            });
            let _ = HANDLE.set(app.handle().clone());
            TrayIconBuilder::with_id(TRAY)
                .icon(picture(Tray::Paused))
                .tooltip("Foreman starts")
                .menu(&menu)
                .show_menu_on_left_click(false)
                .on_tray_icon_event(|t, e| {
                    if let TrayIconEvent::Click { button: MouseButton::Left, button_state: MouseButtonState::Up, .. } = e {
                        open(t.app_handle());
                    }
                })
                .on_menu_event(|app, e| match e.id().as_ref() {
                    "open" => open(app),
                    "pause" => {
                        let s = app.state::<App>();
                        s.engine.say(if s.paused.load(Ordering::SeqCst) { "resume" } else { "pause" });
                    }
                    "quit" => quit(app),
                    _ => {}
                })
                .build(app)?;
            let exe = std::env::current_exe()?;
            let dir = exe.parent().map(|p| p.to_path_buf()).unwrap_or_default();
            let handle = app.handle().clone();
            match engine::place(&dir, |k| std::env::var(k).ok()) {
                Ok(p) => {
                    *handle.state::<App>().place.lock().unwrap() = Some(p.clone());
                    std::thread::spawn(move || follow(handle, p));
                }
                Err(why) => {
                    show(&handle, Tray::Problem, "Foreman is not complete");
                    if !hidden {
                        trouble(&why);
                    }
                    *handle.state::<App>().broken.lock().unwrap() = Some(why);
                }
            }
            Ok(())
        })
        .on_window_event(|w, e| {
            // The window is still in the list now, so another thread looks a moment later.
            if let WindowEvent::Destroyed = e {
                let app = w.app_handle().clone();
                app.state::<App>().wish.lock().unwrap().destroyed();
                std::thread::spawn(move || {
                    std::thread::sleep(Duration::from_secs(2));
                    renew(&app);
                });
            }
            if let WindowEvent::CloseRequested { .. } = e {
                // The X ends the window, and not the app. A new window gets a new one-time address, and no memory stays in use.
                let app = w.app_handle();
                let s = app.state::<App>();
                s.wish.lock().unwrap().closed(); // an answer that comes later opens no window again
                *s.size.lock().unwrap() = w.inner_size().ok().filter(|_| !w.is_maximized().unwrap_or(false));
                if !s.told_close.swap(true, Ordering::SeqCst) {
                    let _ = app.notification().builder().title("Foreman still runs").body("Your agents go on. Find Foreman beside the clock.").show();
                }
            }
        })
        .build(tauri::generate_context!());
    match built {
        Ok(app) => app.run(|_, e| {
            // The last window closed: the tray icon stays. `exit(0)` has a code, and it ends the app.
            if let RunEvent::ExitRequested { code: None, api, .. } = e {
                api.prevent_exit();
            }
        }),
        Err(e) => {
            eprintln!("The Foreman app could not start: {e}");
            std::process::exit(1);
        }
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn the_app_starts_itself_again_one_time_for_a_proven_version() {
        assert!(is_new(Some("0.2.0"), "0.1.0", None));
        assert!(!is_new(None, "0.1.0", None), "a trial has no proof yet");
        assert!(!is_new(Some("0.1.0"), "0.1.0", None), "the same version");
        assert!(!is_new(Some("0.2.0"), "0.1.0", Some("0.2.0")), "a program that has the wrong app inside starts no loop");
        assert!(is_new(Some("0.3.0"), "0.1.0", Some("0.2.0")), "and the next version has its own start");
    }
}
