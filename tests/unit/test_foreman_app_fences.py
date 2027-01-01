"""Fences of the Foreman app (metorite_forge.md §22.2 and §22.3, task 7337).

An agent with the right to run commands can reach the page of the Foreman. So the page must reach nothing of the app.
"""

from __future__ import annotations

import json
import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
APP = ROOT / "apps" / "connectors" / "foreman_app"


def _rust() -> str:
    files = sorted((APP / "src").rglob("*.rs"))
    assert len(files) >= 3, "the scan finds the files"
    return "\n".join(f.read_text(encoding="utf-8") for f in files)


def test_the_page_has_no_access_to_the_app() -> None:
    conf = json.loads((APP / "tauri.conf.json").read_text(encoding="utf-8"))
    assert conf["app"]["withGlobalTauri"] is False
    # An empty list and no `capabilities` folder: Tauri takes each file of that folder when the list is absent.
    assert conf["app"]["security"]["capabilities"] == []
    assert not (APP / "capabilities").exists()
    assert not (APP / "permissions").exists()


def test_the_app_registers_no_command() -> None:
    code = _rust()
    for word in ("tauri::command", "invoke_handler", "generate_handler", "add_capability", "initialization_script", ".eval("):
        assert word not in code, word


def test_the_app_starts_only_the_engine() -> None:
    code = _rust()
    assert len(re.findall(r"Command::new\(", code)) == 1
    assert "Command::new(&place.node)" in code
    assert "screen.json" not in code, "the app never reads the secret of the screen"
    # After a dialog, the words are fixed. Only the folder of the system dialog and the plan of the engine are free.
    asks = (APP / "src" / "asks.rs").read_text(encoding="utf-8")
    assert re.findall(r"&\[(\"[^\]]*)\]", asks) == [
        '"allow", "--project", "saved", "--plan"',
        '"allow", &format!("--project={id}"), &format!("--label={label}"), "--exact", right',
        '"disallow", "--plan"',
        '"disallow", "--exact"',
        '"service", "install"',
        '"update", "--now"',
        '"connect", "--clipboard", "--plan"',
        '"connect", "--clipboard", &format!("--who={check}")',
    ]
    assert 'cmd.arg("--").arg(f)' in code
    # B5: the window is in front at the press, and again after the wait, just before the dialog.
    assert asks.index(".filter(in_front)") < asks.index("sleep(s.asks.wait())") < asks.index("if !in_front(&w)") < asks.index("let end = match what")
    assert ".env" not in code, "the engine sees the environment of the app as it is"
    # A release build takes the engine from `engine.json` only, never from a variable.
    assert 'env("FOREMAN_PROGRAM").filter(|_| cfg!(debug_assertions))' in code


def test_the_first_button_of_each_question_changes_nothing() -> None:
    asks = (APP / "src" / "asks.rs").read_text(encoding="utf-8")
    # rfd makes the first button the default, so Enter presses it (B6).
    assert re.findall(r"MessageButtons::\w+(?:\([^()]*(?:\(\)[^()]*)*\))?", asks) == [
        "MessageButtons::Ok",
        "MessageButtons::OkCancelCustom(NO.into(), act.into())",
        "MessageButtons::YesNoCancelCustom(NO.into(), FILES.into(), COMMANDS.into())",
        "MessageButtons::Ok",
    ]
    for word in ("Folder: {real}", "Project in Metorite: {name}", "Name of the folder in Metorite: {label}"):
        assert word in asks, word
    # The two questions of the tray, "Quit Foreman?" and "Foreman could not pause", go through one function.
    main = (APP / "src" / "main.rs").read_text(encoding="utf-8")
    assert re.findall(r"MessageButtons::\w+(?:\([^()]*(?:\(\)[^()]*)*\))?", main) == [
        "MessageButtons::Ok",
        "MessageButtons::OkCancelCustom(no.into(), yes.into())",
    ]
    assert "if r == MessageDialogResult::Custom(yes.into()) {" in main and "MessageDialogResult::Ok" not in main
    assert re.findall(r'"([^"]+)",\n\s+"([^"]+)",\n\s+move \|\|', main) == [("Quit Foreman", "Cancel"), ("Quit anyway", "Keep it open")]


def test_the_app_never_reads_the_clipboard() -> None:
    # B17: the engine reads the code. The app knows the clipboard only as a word of a sentence and of a command.
    bare = re.sub(r'(?s:r#".*?"#)|"(?:\\.|[^"\\])*"|//[^\n]*', "", _rust())
    assert "fn connect(" in bare, "the strings and the comments went away, and the code stays"
    assert "clipboard" not in bare.lower()
    cargo = (APP / "Cargo.toml").read_text(encoding="utf-8").lower()
    assert "clipboard" not in cargo and "arboard" not in cargo


def test_the_app_opens_one_fixed_address_of_metorite() -> None:
    asks = (APP / "src" / "asks.rs").read_text(encoding="utf-8")
    engine = (ROOT / "apps/connectors/foreman/src/connection.mjs").read_text(encoding="utf-8")
    base = re.search(r"export const APP_URL = '([^']+)';", engine)
    page = re.search(r"export const appAgentsUrl = \(\) => `\$\{APP_URL\}([^`$]+)`;", engine)
    assert base and page
    assert f'const AGENTS: &str = "{base[1]}{page[1]}";' in asks
    assert re.findall(r"browser\((.*?)\)", asks) == ["&u"]
    assert re.findall(r"Url::parse\((.*?)\)", asks) == ["AGENTS"]


def test_nothing_is_saved_before_the_person_said_yes_to_the_question() -> None:
    # The tests of the file hold the same sentences, so they do not count here.
    asks = (APP / "src" / "asks.rs").read_text(encoding="utf-8").split("#[cfg(test)]")[0]
    body = asks[asks.index("fn connect(") :]
    steps = ("Open Metorite", "browser(&u)", "I copied the code", '"--plan"', "who(&plan)", '"Connect this PC"', '"--who={check}"', "connected(&done)")
    places = [body.index(x) for x in steps]
    assert places == sorted(places)
    # A question without its `!` would save after a Cancel, so the whole shape counts.
    ends = re.findall(r'(?m)^    if !agree\(w, "([^"]+)", [^\n]*\) \{\n        return End::No;\n    \}$', body.replace("\r\n", "\n"))
    assert ends == ["Connect this PC to Metorite?", "Copy the setup code", "Connect this PC?"]
    assert body.count("agree(") == 3 and body.count("return End::No;") == 3, "each of the three questions can end it"
    for word in ("Person: {email}", "Machine: {machine}", "Project in Metorite: {project}"):
        assert word in asks, word
    assert "Windows can keep a copy in its clipboard history. Press Windows+V and delete the code there." in asks


def test_the_app_waits_longer_for_the_save_than_its_parts_can_take() -> None:
    # An end between the save and the clear leaves the code on the clipboard, and the person hears nothing of the save.
    src = ROOT / "apps/connectors/foreman/src"

    def number(file: str, pattern: str) -> int:
        found = re.search(pattern, (src / file).read_text(encoding="utf-8"))
        assert found, pattern
        return int(found[1]) // 1000

    clip = number("clipboard.mjs", r"CLIP_MS = (\d+);")
    seal = number("connection.mjs", r"function powershell\(script, input, timeout = (\d+)\)")
    call = number("metorite.mjs", r"(?m)^const TIMEOUT_MS = (\d+);")
    lock = number("store.mjs", r"const end = Date\.now\(\) \+ (\d+);")
    look = number("tree.mjs", r"timeout: (\d+), stdio: \['pipe'")
    assert clip == 10
    # Two looks at the clipboard, two saved tokens that open and two that are sealed, two looks for work, and the lock.
    # Five readers, and each one makes six calls when the server ends its session one time.
    parts = 2 * clip + 4 * seal + 2 * look + lock + 5 * 6 * call
    asks = (APP / "src" / "asks.rs").read_text(encoding="utf-8").split("#[cfg(test)]")[0]
    assert f"that sum is {parts} seconds" in asks
    limit = re.search(r"const SAVE_LIMIT: Duration = Duration::from_secs\((\d+)\);", asks)
    assert limit and int(limit[1]) > parts
    assert '&format!("--who={check}")], None, SAVE_LIMIT)' in asks
    body = asks[asks.index("fn connect(") :]
    assert body.count("failed(&e)") == 2 and "failed(UNREAD)" in body and "End::Failed(e)" not in body


def test_the_app_starts_itself_again_only_with_no_window_and_no_dialog() -> None:
    main = (APP / "src" / "main.rs").read_text(encoding="utf-8")
    assert _rust().count("request_restart()") == 1
    body = main[main.index("fn renew(") : main.index("app.request_restart()")]
    for word in ("s.wish.lock().unwrap().busy()", "&s.quitting, &s.ending", "s.asks.is_open()", "TALKS.load(", "get_webview_window(WINDOW).is_some()", "!is_new(", "p.is_file()"):
        assert word in body, word
    # A new version can come while a dialog is open. The end of the last dialog asks again, and a "Quit anyway" stays a quit.
    end = main[main.index("TALKS.fetch_sub(1") : main.index("fn trouble(")]
    assert "== 1 {" in end and "HANDLE.get()" in end and "renew(app);" in end
    assert "HANDLE.set(app.handle().clone())" in main
    # The end of an ask does the same. One swap of `ending` lets one caller through, so two ends make one start.
    asks = (APP / "src" / "asks.rs").read_text(encoding="utf-8")
    asked = asks[asks.index("pub fn asked(") : asks.index("fn in_front(")]
    assert asked.count("s.asks.end(") == 1 and asked.count("end_ask(") == 2
    assert asked.index("s.asks.end(") < asked.index("renew(&app);") < asked.index("s.asks.wait()")
    assert "s.ending.swap(true" in body
    leave = main[main.index('"Quit anyway"') : main.index("fn heard(")]
    assert ".ending.store(true" in leave.split("app.exit(0)")[0]


def test_only_a_press_of_a_person_says_open() -> None:
    # After a stop of the screen, "open" starts it again and "start" does not. An install can write the files at that time.
    main = (APP / "src" / "main.rs").read_text(encoding="utf-8")
    press = main[main.index("fn open(") : main.index("fn browser(")]
    assert re.findall(r'say\("(\w+)"\)', press) == ["open"]
    assert re.findall(r'say\("(open|start)"\)', main) == ["open", "start", "start"]
    follow = (ROOT / "apps/connectors/foreman/src/screen/follow.mjs").read_text(encoding="utf-8")
    for word in ("open", "start", "pause", "resume", "quit"):
        assert f"word === '{word}'" in follow, word


def test_a_press_asks_the_engine_also_with_an_open_window() -> None:
    # The screen of an open window can be gone, and only the engine can start it again (§22.4). `wish.rs` holds the rules.
    main = (APP / "src" / "main.rs").read_text(encoding="utf-8")
    press = main[main.index("fn open(") : main.index("fn browser(")]
    assert press.index("w.set_focus()") < press.index('say("open")')
    assert re.findall(r"return[^;]*;", press) == ["return trouble(why);"]
    # Each answer goes through the rules.
    for word in (".opened(screen)", ".failed()", ".ended();", ".give_up()"):
        assert word in main, word


def test_only_three_places_ask_for_an_address() -> None:
    # A press on Open, a new screen of an open window, and the first line of an engine child for a wish that waits.
    # Each question counts in `wish.rs`.
    main = (APP / "src" / "main.rs").read_text(encoding="utf-8")
    found = re.findall(r'(\w+)\((?:\|\| )?s\.engine\.say\("(\w+)"\)\)', main)
    assert found == [("pressed", "open"), ("new_screen", "start"), ("asked", "start")]
    assert len(re.findall(r'\.say\("(?:open|start)"\)', _rust())) == 3
    assert "if first.swap(false, Ordering::SeqCst) && wish.wanted()" in main


def test_a_closed_window_stays_closed() -> None:
    # `wish.rs` knows if the window is open (§22.4). The list of Tauri still holds a window for a moment after the X.
    main = (APP / "src" / "main.rs").read_text(encoding="utf-8")
    heard = main[main.index("fn heard(") : main.index("fn show(")]
    assert "new_screen(" in heard and "get_webview_window" not in heard
    window = main[main.index("fn window(") : main.index("fn ask(")]
    # One statement takes the decision, so the lock of the wish ends there and the build never holds it.
    assert "let show = s.wish.lock().unwrap().opened(screen);" in window
    assert window.index(".opened(screen)") < window.index("get_webview_window(WINDOW)")
    assert "let mut wish" not in window and "= s.wish.lock().unwrap();" not in window
    # A window that is not there counts as closed: for a refused address and for a build that failed.
    assert window.count(".not_built()") == 2
    # The wait for the window of an X is a loop, and it ends before the builder.
    assert "let end = Instant::now() + Duration::from_secs(2);" in window
    wait = re.search(
        r"while app\.get_webview_window\(WINDOW\)\.is_some\(\) && Instant::now\(\) < end \{\s*std::thread::sleep\(Duration::from_millis\(50\)\);\s*\}",
        window,
    )
    assert wait and wait.end() < window.index("WebviewWindowBuilder::new(")
    events = main[main.index(".on_window_event(") : main.index(".build(tauri::generate_context!())")]
    destroyed, close = events.split("WindowEvent::CloseRequested")
    assert "s.wish.lock().unwrap().closed();" in close
    # A window can go with no X. Both reports go to `wish.rs`, which knows a late event.
    assert window.index("get_webview_window(WINDOW).is_none()") < window.index(".gone()")
    assert "wish.lock().unwrap().destroyed();" in destroyed
    # The event of the old window can come after the new one counts as open.
    assert ".closed()" not in destroyed and main.count(".closed()") == 1


def test_follow_ends_the_lock_of_the_wish_before_heard() -> None:
    # `heard` takes the same lock on the same thread, so a lock that is still held there hangs the app.
    main = (APP / "src" / "main.rs").read_text(encoding="utf-8")
    body = re.sub(r"//[^\n]*", "", main[main.index("fn follow(") : main.index("fn main(")])
    assert body.count("heard(&app, said);") == 1
    held = body[body.index("let mut wish = s.wish.lock().unwrap();") : body.index("heard(&app, said);")]
    depth = [0]
    for c in held:
        depth.append(depth[-1] + {"{": 1, "}": -1}.get(c, 0))
    assert min(depth) < 0, "the block of the lock ends before `heard`"


def test_a_new_window_never_asks() -> None:
    main = (APP / "src" / "main.rs").read_text(encoding="utf-8")
    body = main[main.index(".on_new_window(") : main.index("NewWindowResponse::Deny")]
    assert "Go::Browser" in body
    assert "ask" not in body.lower()


def test_no_plugin_puts_its_own_confirm_into_the_page() -> None:
    # The dialog plugin replaces `window.confirm` with a function that always reads as yes.
    assert "tauri-plugin-dialog" not in (APP / "Cargo.toml").read_text(encoding="utf-8")


def test_each_address_goes_through_the_gate() -> None:
    main = (APP / "src" / "main.rs").read_text(encoding="utf-8")
    assert main.count("WebviewWindowBuilder::new(") == 1
    assert ".on_navigation(move |to| match gate(&a, to)" in main
    assert ".on_new_window(move |to, _|" in main
    assert "NewWindowResponse::Allow" not in main
    assert ".filter(is_engine)" in main


def test_the_app_and_the_engine_know_the_same_tray_words() -> None:
    tray = (ROOT / "apps/connectors/foreman/src/screen/tray.mjs").read_text(encoding="utf-8")
    found = re.search(r"TRAYS = \[([^\]]+)\]", tray)
    assert found
    words = set(re.findall(r"'(\w+)'", found.group(1)))
    assert words == {"ready", "ask", "problem", "paused"}
    assert {f.stem.removeprefix("tray-") for f in (APP / "icons").glob("tray-*.png")} == words
