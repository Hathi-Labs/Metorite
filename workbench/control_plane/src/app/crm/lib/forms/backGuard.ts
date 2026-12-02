// The browser Back button from an editor with edits that are not saved.
//
// The repo has no router leave guard. The CRM changes view with `history.pushState`
// (`lib/history.ts`), so the one safe tool is a history entry of our own. While
// the editor is dirty it pushes one entry with the same address. A Back press
// then pops that entry, the address does not change, and `onBack` asks the
// member through the shared `ConfirmDialog`. On "Keep editing" the guard puts the
// entry back. On "Leave" the caller goes back once more.

type WindowLike = {
  history: Pick<History, "pushState">;
  location: Pick<Location, "href">;
  addEventListener: (type: "popstate", fn: () => void) => void;
  removeEventListener: (type: "popstate", fn: () => void) => void;
};

/** Push the guard entry and listen for Back. Returns the function that removes the listener. */
export function installBackGuard(win: WindowLike, onBack: () => void): () => void {
  win.history.pushState({ formsGuard: true }, "", win.location.href);
  win.addEventListener("popstate", onBack);
  return () => win.removeEventListener("popstate", onBack);
}

/** Put the guard entry back after "Keep editing". */
export function restoreBackGuard(win: Pick<WindowLike, "history" | "location">): void {
  win.history.pushState({ formsGuard: true }, "", win.location.href);
}
