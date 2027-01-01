//! What the window may show. The page of the engine is the only page of this app.

use tauri::Url;

#[derive(Debug, PartialEq, Eq)]
pub enum Go {
    /// The screen of the engine.
    Here,
    /// A web page: the default browser opens it.
    Browser,
    /// A button of the page asks for one act. The page decides nothing.
    Ask(Ask),
    /// All else: nothing happens.
    No,
}

/// The closed list of the asks (metorite_forge.md §22.3). An ask holds no parameter.
#[derive(Clone, Copy, Debug, PartialEq, Eq)]
pub enum Ask {
    Folder,
    FolderRemove,
    Resume,
    Service,
    Update,
    Connect,
}

/// The whole address is compared, so no word of the page goes any further.
fn ask(to: &Url) -> Option<Ask> {
    match to.as_str() {
        "foreman-ask:folder" => Some(Ask::Folder),
        "foreman-ask:folder-remove" => Some(Ask::FolderRemove),
        "foreman-ask:resume" => Some(Ask::Resume),
        "foreman-ask:service" => Some(Ask::Service),
        "foreman-ask:update" => Some(Ask::Update),
        "foreman-ask:connect" => Some(Ask::Connect),
        _ => None,
    }
}

/// `home` is the address that the engine gave.
pub fn gate(home: &Url, to: &Url) -> Go {
    if to.scheme() == "http" && to.origin() == home.origin() {
        return Go::Here;
    }
    if to.scheme() == "https" && to.username().is_empty() && to.password().is_none() {
        return Go::Browser;
    }
    ask(to).map_or(Go::No, Go::Ask)
}

/// The engine is on this machine, always.
pub fn is_engine(u: &Url) -> bool {
    u.scheme() == "http" && u.host_str() == Some("127.0.0.1") && u.port().is_some()
}

#[cfg(test)]
mod tests {
    use super::*;

    fn u(s: &str) -> Url {
        Url::parse(s).unwrap()
    }

    #[test]
    fn only_the_screen_shows_in_the_window() {
        let home = u("http://127.0.0.1:47821/?c=x");
        assert_eq!(gate(&home, &u("http://127.0.0.1:47821/addon/accounts/")), Go::Here);
        assert_eq!(gate(&home, &u("https://app.metorite.com/projects")), Go::Browser);
        for bad in [
            "http://127.0.0.1:47822/", "http://localhost:47821/", "http://example.com/", "https://a:b@example.com/", "file:///C:/x.html",
            "data:text/html,x", "javascript:1", "ms-settings:x", "tauri://localhost/", "http://tauri.localhost/", "about:blank",
        ] {
            assert_eq!(gate(&home, &u(bad)), Go::No, "{bad}");
        }
    }

    #[test]
    fn an_ask_is_one_whole_word_of_the_list() {
        let home = u("http://127.0.0.1:47821/");
        for (word, it) in [("folder", Ask::Folder), ("folder-remove", Ask::FolderRemove), ("resume", Ask::Resume), ("service", Ask::Service), ("update", Ask::Update), ("connect", Ask::Connect)] {
            assert_eq!(gate(&home, &u(&format!("foreman-ask:{word}"))), Go::Ask(it));
        }
        for bad in [
            "foreman-ask:", "foreman-ask:folders", "foreman-ask:Folder", "foreman-ask:folder?C:/x", "foreman-ask:folder#x", "foreman-ask:folder/", "foreman-ask://folder",
            "foreman-ask:folder%20", "foreman-ask:connect?x", "foreman-ask:connects", "foreman-ask:update?0.2.0", "foreman-asks:folder", "http://foreman-ask/folder",
        ] {
            assert_eq!(gate(&home, &u(bad)), Go::No, "{bad}");
        }
    }

    #[test]
    fn the_engine_is_on_this_machine() {
        assert!(is_engine(&u("http://127.0.0.1:47821/?c=x")));
        for bad in ["http://127.0.0.1/", "https://127.0.0.1:1/", "http://127.0.0.1.example.com:1/", "http://10.0.0.1:1/"] {
            assert!(!is_engine(&u(bad)), "{bad}");
        }
    }
}
