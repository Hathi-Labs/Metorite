//! The Foreman app: one window and one tray icon (metorite_forge.md §21.2 and §21.4).
//!
//! The engine is the Node program `foreman`. This app shows its screen. The page gets no access to this app: there is no
//! command here and no capability, and each address goes through `gate`.
#![cfg_attr(not(debug_assertions), windows_subsystem = "windows")]

mod engine;
mod gate;

use std::sync::atomic::{AtomicBool, Ordering};
use std::sync::Mutex;
use std::time::Duration;

use engine::{Engine, Said, Tray};
use gate::{gate, is_engine, Go};
use tauri::image::Image;
use tauri::menu::{Menu, MenuItem, PredefinedMenuItem};
use tauri::tray::{MouseButton, MouseButtonState, TrayIconBuilder, TrayIconEvent};
use tauri::webview::NewWindowResponse;
use tauri::{include_image, AppHandle, Manager, RunEvent, Url, WebviewUrl, WebviewWindowBuilder, WindowEvent, Wry};
use tauri_plugin_dialog::{DialogExt, MessageDialogButtons, MessageDialogKind};
use tauri_plugin_notification::NotificationExt;

const NAME: &str = "Metorite Foreman";
const WINDOW: &str = "main";
const TRAY: &str = "tray";

struct App {
    engine: Engine,
    pause: MenuItem<Wry>,
    paused: AtomicBool,
    /// The person chose Quit. Only then does the app end.
    quitting: AtomicBool,
    /// A person asked for the window, and the engine did not answer yet.
    wanted: AtomicBool,
    told_close: AtomicBool,
    size: Mutex<Option<tauri::PhysicalSize<u32>>>,
}

fn picture(t: Tray) -> Image<'static> {
    match t {
        Tray::Ready => include_image!("icons/tray-ready.png"),
        Tray::Ask => include_image!("icons/tray-ask.png"),
        Tray::Problem => include_image!("icons/tray-problem.png"),
        Tray::Paused => include_image!("icons/tray-paused.png"),
    }
}

/// Show the window, or ask the engine for an address that opens it.
fn open(app: &AppHandle) {
    if let Some(w) = app.get_webview_window(WINDOW) {
        let _ = w.unminimize();
        let _ = w.show();
        let _ = w.set_focus();
        return;
    }
    let s = app.state::<App>();
    s.wanted.store(true, Ordering::SeqCst);
    s.engine.say("open"); // With no child, the next start of the engine asks again.
}

fn browser(u: &Url) {
    let _ = tauri_plugin_opener::open_url(u.as_str(), None::<&str>);
}

fn window(app: &AppHandle, address: &str) {
    let s = app.state::<App>();
    if !s.wanted.swap(false, Ordering::SeqCst) || app.get_webview_window(WINDOW).is_some() {
        return;
    }
    let Some(home) = Url::parse(address).ok().filter(is_engine) else {
        return trouble(app, "Foreman gave an address that is not on this PC.");
    };
    let (a, b) = (home.clone(), home.clone());
    let mut w = WebviewWindowBuilder::new(app, WINDOW, WebviewUrl::External(home))
        .title("Foreman")
        .inner_size(1080.0, 720.0)
        .min_inner_size(390.0, 480.0)
        .on_navigation(move |to| match gate(&a, to) {
            Go::Here => true,
            Go::Browser => {
                browser(to);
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
        Err(e) => trouble(app, &format!("Windows could not open the window. {e}")),
    }
}

fn trouble(app: &AppHandle, text: &str) {
    app.dialog().message(text).title(NAME).kind(MessageDialogKind::Error).show(|_| {});
}

fn quit(app: &AppHandle) {
    let handle = app.clone();
    app.dialog()
        .message("The agents that work now go on to their end. No new agent starts on this PC until you open Foreman again.")
        .title("Quit Foreman?")
        .buttons(MessageDialogButtons::OkCancelCustom("Quit Foreman".into(), "Cancel".into()))
        .show(move |yes| {
            if yes {
                let s = handle.state::<App>();
                s.quitting.store(true, Ordering::SeqCst);
                if !s.engine.say("quit") {
                    handle.exit(0);
                }
                // The engine ends after the word, and `follow` then ends the app. This is the limit.
                let late = handle.clone();
                std::thread::spawn(move || {
                    std::thread::sleep(Duration::from_secs(30));
                    late.exit(0);
                });
            }
        });
}

fn heard(app: &AppHandle, said: Said) {
    let s = app.state::<App>();
    match said {
        Said::Tray { tray, line, paused } => {
            s.paused.store(paused, Ordering::SeqCst);
            let _ = s.pause.set_text(if paused { "Take new agents" } else { "Pause new agents" });
            let _ = s.pause.set_enabled(true);
            show(app, tray, &line);
        }
        // This is the thread of `follow`. On Windows, a window that an event handler of the main thread makes can hang.
        Said::Open(address) => window(app, &address),
        Said::OpenFailed(why) => {
            if s.wanted.swap(false, Ordering::SeqCst) {
                trouble(app, &why);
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
fn follow(app: AppHandle, place: engine::Place) {
    let mut wait = 1;
    loop {
        let s = app.state::<App>();
        let began = std::time::Instant::now();
        let first = AtomicBool::new(true);
        let r = s.engine.run(&place, |said| {
            if first.swap(false, Ordering::SeqCst) && s.wanted.load(Ordering::SeqCst) && !matches!(said, Said::Open(_)) {
                s.engine.say("open");
            }
            heard(&app, said);
        });
        if s.quitting.load(Ordering::SeqCst) {
            return app.exit(0);
        }
        let _ = s.pause.set_enabled(false);
        show(&app, Tray::Problem, "Foreman does not answer. It tries again.");
        if r.is_err() && s.wanted.swap(false, Ordering::SeqCst) {
            trouble(&app, &format!("Foreman could not start {}. Install Node, or install Foreman again from Metorite.", place.node.display()));
        }
        wait = if began.elapsed() > Duration::from_secs(60) { 1 } else { (wait * 2).min(60) };
        std::thread::sleep(Duration::from_secs(wait));
    }
}

fn main() {
    // A start at sign-in shows no window.
    let hidden = std::env::args().any(|a| a == "--tray");
    let built = tauri::Builder::default()
        .plugin(tauri_plugin_single_instance::init(|app, args, _| {
            if !args.iter().any(|a| a == "--tray") {
                open(app);
            }
        }))
        .plugin(tauri_plugin_dialog::init())
        .plugin(tauri_plugin_notification::init())
        .setup(move |app| {
            let first = MenuItem::with_id(app, "open", "Open Foreman", true, None::<&str>)?;
            let pause = MenuItem::with_id(app, "pause", "Pause new agents", false, None::<&str>)?;
            let last = MenuItem::with_id(app, "quit", "Quit Foreman", true, None::<&str>)?;
            let menu = Menu::with_items(app, &[&first, &pause, &PredefinedMenuItem::separator(app)?, &last])?;
            app.manage(App {
                engine: Engine::default(),
                pause,
                paused: AtomicBool::new(false),
                quitting: AtomicBool::new(false),
                wanted: AtomicBool::new(!hidden),
                told_close: AtomicBool::new(false),
                size: Mutex::new(None),
            });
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
                    std::thread::spawn(move || follow(handle, p));
                }
                Err(why) => {
                    show(&handle, Tray::Problem, "Foreman is not complete");
                    trouble(&handle, &why);
                }
            }
            Ok(())
        })
        .on_window_event(|w, e| {
            if let WindowEvent::CloseRequested { .. } = e {
                // The X ends the window, and not the app. A new window gets a new one-time address, and no memory stays in use.
                let app = w.app_handle();
                let s = app.state::<App>();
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
