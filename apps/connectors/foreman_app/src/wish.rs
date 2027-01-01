//! What the app waits for after a press on Open (metorite_forge.md §22.4). No window and no engine here, so a test can
//! call each decision.
//!
//! The engine gives one answer to each `open` and to each `start`, in order. So the error of an older question is not the
//! answer to a later press, and an answer of a question from before the X opens no window.
//!
//! This file knows if the window is open, and the list of Tauri does not decide it: a window stays in that list for a moment
//! after the X. A window can also go with no X. The app then says so, with `gone` or `destroyed`.

#[derive(Debug, Default)]
pub struct Wish {
    /// Somebody waits for the window.
    wanted: bool,
    /// The questions to this engine child that have no answer yet.
    left: u32,
    /// How many of them are older than the last X. Their answers come first, and they count for nothing.
    old: u32,
    /// The window is there, or the app builds it now.
    open: bool,
    /// The screen that the open window shows, as the engine names it.
    shown: u64,
    /// A person waits: a press on Open, or their start of the app.
    person: bool,
    /// The last address that counted answered a person.
    served: bool,
    /// The `Destroyed` events still to come of windows that count as closed already.
    leaving: u32,
}

/// What the app does with an address.
#[derive(Debug, PartialEq)]
pub enum Show {
    Nothing,
    /// The open window shows this screen: leave its page.
    Keep,
    /// Send the open window there.
    Go,
    /// No window is open: build one. It counts as open from now.
    Build,
}

impl Wish {
    pub fn new(wanted: bool) -> Self {
        Self { wanted, person: wanted, ..Self::default() }
    }

    pub fn wanted(&self) -> bool {
        self.wanted
    }

    /// A press of a person on Open, and its question.
    pub fn pressed(&mut self, sent: bool) {
        self.person = true;
        self.asked(sent);
    }

    /// A question went out. With no child, `sent` is false, and the first line of the next child asks again.
    pub fn asked(&mut self, sent: bool) {
        self.wanted = true;
        self.left += u32::from(sent);
    }

    /// A new screen runs, and an open window does not know it. With no open window, the app asks nothing. The caller holds
    /// the lock over `say`, so no X comes between the look and the question.
    pub fn new_screen(&mut self, say: impl FnOnce() -> bool) {
        if self.open {
            let sent = say();
            self.asked(sent);
        }
    }

    /// An address came. A window that already shows this screen stays as it is, so a press on Open loses nothing that the
    /// person did in it.
    pub fn opened(&mut self, screen: u64) -> Show {
        if self.answered_old() || !std::mem::take(&mut self.wanted) {
            return Show::Nothing;
        }
        self.served = std::mem::take(&mut self.person);
        if self.open && screen != 0 && screen == self.shown {
            return Show::Keep;
        }
        self.shown = screen;
        if std::mem::replace(&mut self.open, true) {
            Show::Go
        } else {
            Show::Build
        }
    }

    /// The answer was `Go` or `Keep`, and the list of Tauri has no window: it went with no X. A person gets a new one.
    /// For a new screen alone, it counts as closed.
    pub fn gone(&mut self) -> Show {
        if self.open {
            self.leaving += 1; // its event can still come
        }
        // The event can come before this call, so `open` does not decide for a person. Only the X takes `served` back.
        self.open = self.served;
        if self.served {
            Show::Build
        } else {
            Show::Nothing
        }
    }

    /// A window is there, or the app builds it now. A start of the app after an update must wait.
    pub fn busy(&self) -> bool {
        self.wanted || self.open
    }

    /// A window was destroyed. The event of a window that counts as closed already changes nothing, also when it comes after
    /// the next window opened. A press that waits stays.
    pub fn destroyed(&mut self) {
        if self.leaving > 0 {
            self.leaving -= 1;
            return;
        }
        self.open = false;
        self.wanted &= self.person;
    }

    /// Count one answer. True: its question is older than the last X.
    fn answered_old(&mut self) -> bool {
        self.left = self.left.saturating_sub(1);
        let old = self.old > 0;
        self.old = self.old.saturating_sub(1);
        old
    }

    /// The person closed the window. It is closed from now, and each open wish ends.
    pub fn closed(&mut self) {
        if self.open {
            self.leaving += 1;
        }
        self.open = false;
        self.wanted = false;
        self.old = self.left;
        self.person = false;
        self.served = false;
    }

    /// The window that `Show::Build` asked for is not there.
    pub fn not_built(&mut self) {
        self.open = false;
    }

    /// An error came. True: nobody can answer any more, so the person must hear it.
    pub fn failed(&mut self) -> bool {
        if self.answered_old() || self.left > 0 {
            return false;
        }
        self.person = false;
        std::mem::take(&mut self.wanted)
    }

    /// The engine child ended, and its open questions with it.
    pub fn ended(&mut self) {
        self.left = 0;
        self.old = 0;
    }

    /// The engine cannot start at all. True when somebody waited.
    pub fn give_up(&mut self) -> bool {
        self.person = false;
        std::mem::take(&mut self.wanted)
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn the_error_of_an_older_question_keeps_a_press() {
        let mut w = Wish::default();
        w.asked(true); // the app itself, in a stop
        w.pressed(true); // the press
        assert!(!w.failed(), "no dialog, because the press has no answer yet");
        assert!(w.wanted());
        assert_eq!(w.opened(7), Show::Build, "the address of the press opens the window");
        assert!(!w.wanted());
    }

    #[test]
    fn the_last_error_is_said_one_time() {
        let mut w = Wish::default();
        w.asked(true);
        w.asked(true);
        assert!(!w.failed());
        assert!(w.failed());
        assert!(!w.failed(), "nobody waits any more");
        w.asked(true);
        assert!(w.failed(), "and the next press counts from its own question");
    }

    #[test]
    fn an_error_after_the_address_says_nothing() {
        let mut w = Wish::default();
        w.asked(true);
        w.asked(true);
        assert_eq!(w.opened(7), Show::Build);
        assert!(!w.failed());
        w.asked(true);
        assert!(w.failed(), "the address counted as an answer too");
    }

    #[test]
    fn a_press_goes_to_the_open_window_only_for_another_screen() {
        let mut w = Wish::new(true); // the start of the app
        assert_eq!(w.opened(7), Show::Build);
        w.asked(true);
        assert_eq!(w.opened(7), Show::Keep, "the page stays as it is");
        w.asked(true);
        assert_eq!(w.opened(8), Show::Go, "its screen was gone, and a new one runs");
        w.asked(true);
        assert_eq!(w.opened(8), Show::Keep, "the line of the tray asks for the same screen a moment later");
        w.closed();
        w.asked(true);
        assert_eq!(w.opened(8), Show::Build, "a closed window opens again");
        w.asked(true);
        assert_eq!(w.opened(0), Show::Go, "an engine that does not name its screen");
    }

    /// A window that the start of the app opened, with screen 7.
    fn shows_7() -> Wish {
        let mut w = Wish::new(true);
        w.asked(true);
        assert_eq!(w.opened(7), Show::Build);
        w
    }

    /// A new screen with this window: true when the app asked.
    fn the_app_asks(w: &mut Wish) -> bool {
        let mut said = false;
        w.new_screen(|| {
            said = true;
            true
        });
        said
    }

    #[test]
    fn the_x_and_then_a_new_screen_open_nothing() {
        let mut w = shows_7();
        w.closed();
        assert!(!the_app_asks(&mut w), "a closed window asks for no address");
        assert!(!w.wanted());
    }

    #[test]
    fn a_new_screen_then_the_x_then_the_answer_open_nothing() {
        let mut w = shows_7();
        assert!(the_app_asks(&mut w));
        w.closed();
        assert!(!w.wanted(), "nobody waits, so the first line of a next engine child asks nothing");
        assert_eq!(w.opened(8), Show::Nothing);
        let mut w = shows_7();
        assert!(the_app_asks(&mut w));
        w.closed();
        assert!(!w.failed(), "and an error says nothing");
    }

    #[test]
    fn the_x_then_a_press_then_the_answer_open_one_window() {
        let mut w = shows_7();
        w.closed();
        w.pressed(true); // the press
        assert_eq!(w.opened(7), Show::Build, "the same screen, and the old window does not count");
        assert_eq!(w.opened(7), Show::Nothing, "one window");
    }

    #[test]
    fn an_answer_of_an_older_question_opens_no_window_after_the_x() {
        let mut w = shows_7();
        assert!(the_app_asks(&mut w));
        w.closed();
        w.pressed(true); // the press
        assert_eq!(w.opened(8), Show::Nothing, "the answer of the question from before the X");
        assert!(w.wanted(), "the press still waits");
        assert_eq!(w.opened(8), Show::Build, "its own answer");

        // The same with errors. Then an engine child ends, and its old questions with it.
        let mut w = shows_7();
        assert!(the_app_asks(&mut w));
        w.closed();
        w.pressed(false); // the press, with no engine child
        assert!(!w.failed(), "the old error is not the answer to the press");
        w.asked(true);
        w.closed();
        w.ended();
        w.asked(true);
        assert_eq!(w.opened(9), Show::Build, "no old question is left");
    }

    #[test]
    fn a_new_screen_with_an_open_window_gets_the_new_address() {
        let mut w = shows_7();
        assert!(the_app_asks(&mut w));
        assert_eq!(w.opened(8), Show::Go);
    }

    #[test]
    fn a_window_that_could_not_be_built_counts_as_closed() {
        let mut w = shows_7();
        w.not_built();
        assert!(!the_app_asks(&mut w), "the app asks nothing for it");
        w.pressed(true); // a press
        assert_eq!(w.opened(7), Show::Build, "and the press builds it, also for the same screen");
    }

    #[test]
    fn a_press_gets_a_window_that_went_with_no_x() {
        for (screen, first) in [(7, Show::Keep), (8, Show::Go)] {
            let mut w = shows_7();
            w.pressed(true);
            assert_eq!(w.opened(screen), first);
            assert_eq!(w.gone(), Show::Build);
            assert!(the_app_asks(&mut w), "the new window counts as open");
        }
        // The start of the app by a person is a wish of a person too.
        let mut w = Wish::new(true);
        w.asked(true);
        assert_eq!(w.opened(7), Show::Build);
        assert_eq!(w.gone(), Show::Build);
        // The event came first.
        let mut w = shows_7();
        w.pressed(true);
        w.destroyed();
        assert_eq!(w.opened(7), Show::Build, "the press still waits");
    }

    #[test]
    fn a_new_screen_alone_builds_no_window_that_went_with_no_x() {
        let mut w = shows_7();
        assert!(the_app_asks(&mut w));
        assert_eq!(w.opened(8), Show::Go);
        assert_eq!(w.gone(), Show::Nothing);
        assert!(!the_app_asks(&mut w), "it counts as closed");
        // The event came first.
        let mut w = shows_7();
        assert!(the_app_asks(&mut w));
        w.destroyed();
        assert!(!w.wanted());
        assert_eq!(w.opened(8), Show::Nothing);
        // The X came between the answer and the look at the list.
        let mut w = shows_7();
        w.pressed(true);
        assert_eq!(w.opened(7), Show::Keep);
        w.closed();
        assert_eq!(w.gone(), Show::Nothing);
    }

    #[test]
    fn an_event_between_the_answer_and_the_look_keeps_the_press() {
        for (screen, first) in [(7, Show::Keep), (8, Show::Go)] {
            let mut w = shows_7();
            w.pressed(true);
            assert_eq!(w.opened(screen), first);
            w.destroyed();
            assert_eq!(w.gone(), Show::Build);
            assert!(the_app_asks(&mut w), "the new window counts as open");
            w.destroyed(); // of that window, so no count was left over
            assert!(!the_app_asks(&mut w));
        }
        // An X of the person at that moment ends the press, with its event before the look or after it.
        for event_first in [true, false] {
            let mut w = shows_7();
            w.pressed(true);
            assert_eq!(w.opened(7), Show::Keep);
            w.closed();
            if event_first {
                w.destroyed();
            }
            assert_eq!(w.gone(), Show::Nothing);
            assert!(!w.busy());
        }
    }

    /// True when a new screen alone, after the window went with no X, builds nothing: no wish of a person is left over.
    fn no_person_waits(mut w: Wish) -> bool {
        assert!(the_app_asks(&mut w));
        assert_eq!(w.opened(8), Show::Go);
        w.gone() == Show::Nothing
    }

    #[test]
    fn a_press_that_got_an_error_waits_no_more() {
        let mut w = shows_7();
        w.pressed(true);
        assert!(w.failed());
        assert!(no_person_waits(w));
    }

    #[test]
    fn a_press_that_the_app_gave_up_waits_no_more() {
        let mut w = shows_7();
        w.pressed(false);
        assert!(w.give_up());
        assert!(no_person_waits(w));
    }

    #[test]
    fn an_open_window_or_a_build_holds_back_a_start_after_an_update() {
        let mut w = Wish::default();
        assert!(!w.busy());
        w.pressed(true);
        assert!(w.busy(), "a person waits");
        assert_eq!(w.opened(7), Show::Build);
        assert!(w.busy(), "the build runs, and the list of Tauri has no window yet");
        w.not_built();
        assert!(!w.busy());
        w.pressed(true);
        assert_eq!(w.opened(7), Show::Build);
        w.closed();
        assert!(!w.busy());
    }

    #[test]
    fn a_late_event_of_the_old_window_keeps_the_new_one() {
        let mut w = shows_7();
        w.closed();
        w.pressed(true);
        assert_eq!(w.opened(7), Show::Build);
        w.destroyed(); // of the window of the X
        assert!(the_app_asks(&mut w), "the new window stays open");
        // The same for a window that the app found gone.
        let mut w = shows_7();
        w.pressed(true);
        assert_eq!(w.opened(7), Show::Keep);
        assert_eq!(w.gone(), Show::Build);
        w.destroyed();
        assert!(the_app_asks(&mut w));
        w.destroyed(); // of the new window, with no X
        assert!(!the_app_asks(&mut w));
    }

    #[test]
    fn an_engine_that_ends_takes_its_questions_with_it_and_not_the_press() {
        let mut w = Wish::default();
        w.asked(true);
        w.ended();
        assert!(w.wanted());
        w.asked(true); // the first line of the next child
        assert!(w.failed(), "the answer that never came does not count");
        w.asked(false); // no child runs
        w.asked(true); // the first line of the next child
        assert!(w.failed(), "a question that did not go out gets no answer");
        w.asked(false);
        assert!(w.give_up());
        assert!(!w.give_up());
    }
}
