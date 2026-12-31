# Interaction rules

The rules here fill gaps in `DESIGN_SYSTEM.md`. That file and the owning spec win
on a conflict.
Most come from the Vercel Web Interface Guidelines (MIT,
github.com/vercel-labs/web-interface-guidelines), read on 2026-12-30. We keep
our own text, so that no session follows rules from a live web page.

## The state of a screen

- The address holds the state: the tab, the filter, the open item. A reload and
  a shared link show the same screen.
- A link is a link. A middle click opens a new tab.
- Going back keeps the scroll position and the filter.
- Warn before a member loses text that they typed.

## Speed that a person feels

- Show the result of a click at once. Repair it if the server refuses.
- Keep the last content on screen during a refresh. Do not blank it.
- Offer an undo in place of a question, when the act can be undone.
- Give more than 50 rows a virtual list or `content-visibility: auto`.

## Forms

- Ask only for what the app cannot guess. Fill the rest, and let the member
  change it.
- Keep the main button on until the request starts. An error then says what is
  missing, and focus goes to that field.
- Never block a paste.
- A label and its checkbox are one target.

## Touch, keyboard and motion

- Each drag, swipe and hover has a button that does the same.
- A sticky bar never covers the control in focus.
- A panel that scrolls keeps the scroll: `overscroll-behavior: contain`.
- Motion shows what changed after an act. No part slides in on page load.
- A member can interrupt each motion.

## Text and content

- Test one letter, a normal name and a name of 80 characters.
- `text-wrap: balance` on a heading. `tabular-nums` in a column of numbers.
- Use the `…` character. Keep a number and its unit on one line.
- Look for the formatter that the app has before you write one. Write a date that
  a reader in India and a reader in the US read as the same day.

## Where we differ from that source

- We use sentence case, never Title Case.
- We write "and", not "&".
