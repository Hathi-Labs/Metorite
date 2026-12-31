//! What the window may show. The page of the engine is the only page of this app.

use tauri::Url;

#[derive(Debug, PartialEq, Eq)]
pub enum Go {
    /// The screen of the engine.
    Here,
    /// A web page: the default browser opens it.
    Browser,
    /// All else: nothing happens.
    No,
}

/// `home` is the address that the engine gave.
pub fn gate(home: &Url, to: &Url) -> Go {
    if to.scheme() == "http" && to.origin() == home.origin() {
        return Go::Here;
    }
    if to.scheme() == "https" && to.username().is_empty() && to.password().is_none() {
        return Go::Browser;
    }
    Go::No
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
    fn the_engine_is_on_this_machine() {
        assert!(is_engine(&u("http://127.0.0.1:47821/?c=x")));
        for bad in ["http://127.0.0.1/", "https://127.0.0.1:1/", "http://127.0.0.1.example.com:1/", "http://10.0.0.1:1/"] {
            assert!(!is_engine(&u(bad)), "{bad}");
        }
    }
}
