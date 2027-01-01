//! What the app waits for after a press on Open (metorite_forge.md §22.4). No window and no engine here, so a test can
//! call each decision.
//!
//! The engine gives one answer to each `open` and to each `start`, in order. So the error of an older question is not the
//! answer to a later press.

#[derive(Debug, Default)]
pub struct Wish {
    /// Somebody waits for the window.
    wanted: bool,
    /// The questions to this engine child that have no answer yet.
    left: u32,
    /// The screen that the open window shows, as the engine names it.
    shown: u64,
}

impl Wish {
    pub fn new(wanted: bool) -> Self {
        Self { wanted, ..Self::default() }
    }

    pub fn wanted(&self) -> bool {
        self.wanted
    }

    /// A question went out. With no child, `sent` is false, and the first line of the next child asks again.
    pub fn asked(&mut self, sent: bool) {
        self.wanted = true;
        self.left += u32::from(sent);
    }

    /// An address came. True: open the window with it, or send the open window there. A window that already shows this
    /// screen stays as it is, so a press on Open loses nothing that the person did in it.
    pub fn opened(&mut self, screen: u64, window: bool) -> bool {
        self.left = self.left.saturating_sub(1);
        if !std::mem::take(&mut self.wanted) || (window && screen != 0 && screen == self.shown) {
            return false;
        }
        self.shown = screen;
        true
    }

    /// An error came. True: nobody can answer any more, so the person must hear it.
    pub fn failed(&mut self) -> bool {
        self.left = self.left.saturating_sub(1);
        self.left == 0 && std::mem::take(&mut self.wanted)
    }

    /// The engine child ended, and its open questions with it.
    pub fn ended(&mut self) {
        self.left = 0;
    }

    /// The person closed the window, or the engine cannot start at all. True when somebody waited.
    pub fn give_up(&mut self) -> bool {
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
        w.asked(true); // the press
        assert!(!w.failed(), "no dialog, because the press has no answer yet");
        assert!(w.wanted());
        assert!(w.opened(7, false), "the address of the press opens the window");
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
        assert!(w.opened(7, false));
        assert!(!w.failed());
        w.asked(true);
        assert!(w.failed(), "the address counted as an answer too");
    }

    #[test]
    fn a_press_goes_to_the_open_window_only_for_another_screen() {
        let mut w = Wish::new(true); // the start of the app
        assert!(w.opened(7, false));
        w.asked(true);
        assert!(!w.opened(7, true), "the page stays as it is");
        w.asked(true);
        assert!(w.opened(8, true), "its screen was gone, and a new one runs");
        w.asked(true);
        assert!(!w.opened(8, true), "the line of the tray asks for the same screen a moment later");
        w.asked(true);
        assert!(w.opened(8, false), "a closed window opens again");
        w.asked(true);
        assert!(w.opened(0, true), "an engine that does not name its screen");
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
