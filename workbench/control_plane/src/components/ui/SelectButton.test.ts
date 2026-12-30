/**
 * The filter row's arrow rule — H-94 direction 2, pinned.
 *
 * ⚠️ Owner direction, 2026-08-26: *"Every dropdown in the row becomes a
 * button. At the default value, draw a two-headed arrow in place of the single
 * down arrow."*
 *
 * A row of four controls all showing a down chevron says nothing about which
 * of them are doing anything. The arrow is the only cue besides the active
 * tint, and it is the one that survives when colour does not — so it is worth
 * a test rather than a screenshot.
 *
 * ⚠️ **Why a pure function and not a rendered assertion.**
 * `vitest.config.ts` is `environment: "node"`, so there is no DOM to render
 * into. The alternative was a source-text fence, and this repo has now watched
 * two of those pass on a value they existed to reject — `"7to14d".isalnum()`
 * and a regex that could not see an f-string hole. A function that takes the
 * two inputs and returns the answer cannot lie about itself.
 */
import { describe, expect, it } from "vitest";

import { createElement } from "react";
import { renderToStaticMarkup } from "react-dom/server";

import Icon from "@/components/Icon";
import { statusAccent } from "@/lib/statusAccent";

import {
  SelectButton,
  SelectList,
  arrowFor,
  claimEscape,
  filterOptions,
  groupOptions,
  selectPanelReducer,
  type SelectOption,
} from "./SelectButton";

describe("arrowFor", () => {
  it("draws TWO heads at the default", () => {
    expect(arrowFor("", "")).toBe("ChevronsUpDown");
    expect(arrowFor("status", "status")).toBe("ChevronsUpDown");
  });

  it("draws ONE head once the control is doing something", () => {
    expect(arrowFor("assignee", "status")).toBe("ChevronDown");
    expect(arrowFor("todo", "")).toBe("ChevronDown");
  });

  it("⚠️ treats an empty default as a real default, not as absent", () => {
    // Status and Assignee both default to `""` — "Any status", "Anyone". A
    // falsy check instead of an equality check would give those two a single
    // chevron forever, which is exactly the state the row is meant to escape.
    expect(arrowFor("", "")).toBe("ChevronsUpDown");
  });

  it("is not fooled by a value that merely looks empty", () => {
    expect(arrowFor(" ", "")).toBe("ChevronDown");
    expect(arrowFor("0", "")).toBe("ChevronDown");
  });

  it("returns names the icon pack actually has", () => {
    // Both are Lucide names. A typo here renders nothing at all, and an
    // absent glyph in a 28px button is very easy to miss.
    for (const name of [arrowFor("a", "a"), arrowFor("a", "b")]) {
      expect(name).toMatch(/^Chevron/);
    }
  });
});

describe("the accessible name (OI-6a, task 7092)", () => {
  const options = [{ value: "", label: "Choose a state" }, { value: "MH", label: "Maharashtra" }];
  const nameOf = (value: string, more: object = {}) =>
    /aria-label="([^"]*)"/.exec(
      renderToStaticMarkup(createElement(SelectButton, { label: "State", value, options, onChange: () => {}, ...more })),
    )?.[1];

  it("says the chosen value when the caller asks for it", () => {
    expect(nameOf("MH", { nameHasValue: true })).toBe("State: Maharashtra");
    expect(nameOf("", { nameHasValue: true })).toBe("State: Choose a state");
  });

  it("stays the label for each other caller", () => {
    expect(nameOf("MH")).toBe("State");
    expect(nameOf("zz", { nameHasValue: true })).toBe("State");
  });
});

describe("the task body's Status list paints above the focused task", () => {
  it("passes layer=top, over My Tasks' TaskFocusModal at z-[80]", async () => {
    const { readFileSync } = await import("node:fs");
    const { fileURLToPath } = await import("node:url");
    const body = readFileSync(
      fileURLToPath(new URL("../../app/projects/components/TaskBody.tsx", import.meta.url)),
      "utf-8",
    );
    const status = body.match(/<SelectButton\s+label="Status"[\s\S]*?\/>/)?.[0] ?? "";
    expect(status).toContain('layer="top"');
  });
});

describe("filterOptions (WS-27bn R5b)", () => {
  const options = [
    { value: "", label: "Everyone", group: "Everyone" },
    { value: "person:a@x.test", label: "Ana Shah", hint: "a@x.test", group: "People" },
    { value: "team:hw", label: "Hardware team", group: "Teams" },
  ];

  it("keeps every option for an empty query", () => {
    expect(filterOptions(options, "  ")).toEqual(options);
  });

  it("matches the label or the hint, in any case", () => {
    expect(filterOptions(options, "SHAH").map((o) => o.value)).toEqual(["person:a@x.test"]);
    expect(filterOptions(options, "a@x").map((o) => o.value)).toEqual(["person:a@x.test"]);
    expect(filterOptions(options, "hard").map((o) => o.group)).toEqual(["Teams"]);
    expect(filterOptions(options, "zzz")).toEqual([]);
  });

  it("matches a hidden search key, which the list never draws", () => {
    const keyed = [
      ...options,
      { value: "person:b@x.test", label: "Bo Lin", keywords: "b@x.test", group: "People" },
    ];
    expect(filterOptions(keyed, "B@X").map((o) => o.value)).toEqual(["person:b@x.test"]);
    const markup = renderToStaticMarkup(
      createElement(SelectList, {
        label: "Subject",
        listId: "K",
        value: "",
        options: keyed,
        filtering: true,
        structured: true,
        query: "",
        onQuery: () => {},
        onPick: () => {},
      })
    );
    expect(markup).toContain("Bo Lin");
    expect(markup).not.toContain("b@x.test");
  });
});

describe("(4) every close clears the filter query (R5b-1 repair)", () => {
  const typed = selectPanelReducer(
    selectPanelReducer({ open: false, query: "" }, { type: "toggle" }),
    { type: "query", query: "ana" }
  );

  it("the query holds while the list is open", () => {
    expect(typed).toEqual({ open: true, query: "ana" });
  });

  it("an outside click, Escape or a pick clears it", () => {
    expect(selectPanelReducer(typed, { type: "close" })).toEqual({ open: false, query: "" });
  });

  it("a second click on the trigger clears it", () => {
    const shut = selectPanelReducer(typed, { type: "toggle" });
    expect(shut).toEqual({ open: false, query: "" });
    // And it opens again with no filter.
    expect(selectPanelReducer(shut, { type: "toggle" })).toEqual({ open: true, query: "" });
  });

  it("a closed list takes no query", () => {
    expect(selectPanelReducer({ open: false, query: "" }, { type: "query", query: "x" }).query).toBe("");
  });
});

describe("(5) the filter box sits above the listbox, and each group is a group", () => {
  const grouped: SelectOption[] = [
    { value: "", label: "Everyone", group: "Everyone" },
    { value: "person:a@x.test", label: "Ana", hint: "a@x.test", group: "People" },
    { value: "person:b@x.test", label: "Ben", group: "People" },
    { value: "team:hw", label: "Hardware team", group: "Teams" },
  ];
  const render = (options: SelectOption[], filtering: boolean, structured: boolean) =>
    renderToStaticMarkup(
      createElement(SelectList, {
        label: "Subject",
        listId: "L",
        value: "",
        options,
        filtering,
        structured,
        query: "",
        onQuery: () => {},
        onPick: () => {},
      })
    );

  it("groupOptions cuts runs in order", () => {
    expect(groupOptions(grouped).map((g) => [g.group, g.options.length])).toEqual([
      ["Everyone", 1],
      ["People", 2],
      ["Teams", 1],
    ]);
  });

  it("the input is outside role=listbox, and the groups are inside it", () => {
    const html = render(grouped, true, true);
    const input = html.indexOf("<input");
    const listbox = html.indexOf('role="listbox"');
    expect(input).toBeGreaterThanOrEqual(0);
    expect(listbox).toBeGreaterThan(input);
    // Nothing but options and groups inside the listbox.
    const inside = html.slice(listbox);
    expect(inside).not.toContain("<input");
    for (const g of ["Everyone", "People", "Teams"]) {
      expect(inside).toContain(`role="group" aria-label="${g}"`);
    }
    expect(inside.match(/role="option"/g)?.length).toBe(4);
  });

  it("draws a description UNDER the label, and keeps the hint beside it (I-10b)", () => {
    const stages: SelectOption[] = [
      { value: "todo", label: "To do", description: "Committed and not started." },
      { value: "x", label: "Plain", hint: "2" },
    ];
    const html = render(stages, false, false);
    const label = html.indexOf(">To do<");
    const meaning = html.indexOf("Committed and not started.");
    expect(label).toBeGreaterThan(0);
    expect(meaning).toBeGreaterThan(label);
    // The description is its own block line, and it wraps.
    expect(html).toMatch(/class="block[^"]*whitespace-normal[^"]*">Committed and not started\./);
    // An option with no description renders as before, hint beside the label.
    expect(html).toContain('>Plain</span><span class="shrink-0 text-[11px] text-muted-foreground">2</span>');
  });

  it("a plain list renders option rows only, as before R5b", () => {
    const plain: SelectOption[] = [
      { value: "a", label: "A" },
      { value: "b", label: "B", hint: "2" },
    ];
    const html = render(plain, false, false);
    expect(html.startsWith('<button type="button" role="option"')).toBe(true);
    expect(html).not.toContain('role="listbox"');
    expect(html).not.toContain('role="group"');
    expect(html).not.toContain("<input");
  });
});

describe("(6) an option shows its icon or its colour (task #417)", () => {
  const render = (options: SelectOption[], value = "") =>
    renderToStaticMarkup(
      createElement(SelectList, {
        label: "Icon",
        listId: "M",
        value,
        options,
        filtering: false,
        structured: false,
        query: "",
        onQuery: () => {},
        onPick: () => {},
      })
    );
  const trigger = (options: SelectOption[], value: string) =>
    renderToStaticMarkup(
      createElement(SelectButton, { label: "Icon for Bug", value, options, onChange: () => {} })
    );

  it("draws the icon of an option that names one, before the label", () => {
    const html = render([{ value: "Bug", label: "Bug", icon: "Bug" }]);
    const glyph = html.indexOf("lucide-bug");
    expect(glyph).toBeGreaterThan(0);
    expect(html.indexOf(">Bug</span>")).toBeGreaterThan(glyph);
  });

  it("keeps the icon out of the accessible name", () => {
    const html = render([{ value: "Bug", label: "Bug", icon: "Bug" }]);
    expect(html).toMatch(/<svg[^>]*lucide-bug[^>]*aria-hidden="true"/);
    // The row's only text is the label.
    expect(html.replace(/<[^>]+>/g, "")).toBe("Bug");
  });

  it("draws a solid dot from the shared vocabulary for an option with a swatch", () => {
    const html = render([{ value: "green", label: "green", swatch: "green" }]);
    const dot = statusAccent({ color: "green" }).dot;
    expect(html).toContain(
      `<span aria-hidden="true" data-swatch="green" class="h-2.5 w-2.5 shrink-0 rounded-full ${dot}"></span>`
    );
    expect(html.indexOf(">green</span>")).toBeGreaterThan(html.indexOf("data-swatch"));
  });

  it("draws an option with neither field exactly as before", () => {
    const html = render([{ value: "a", label: "A" }], "a");
    expect(html).toBe(
      '<button type="button" role="option" aria-selected="true" ' +
        'class="flex w-full items-center gap-2 rounded px-2 py-1 text-left text-xs glass:rounded-lg hover:bg-muted bg-muted font-medium">' +
        '<span class="min-w-0 flex-1 truncate pr-px">A</span></button>'
    );
    expect(html).not.toContain("<svg");
    expect(html).not.toContain("data-swatch");
  });

  it("the closed trigger shows the chosen option's icon, then its name", () => {
    const options: SelectOption[] = [
      { value: "Circle", label: "Circle", icon: "Circle" },
      { value: "Bug", label: "Bug", icon: "Bug" },
    ];
    const html = trigger(options, "Bug");
    const chosen = renderToStaticMarkup(
      createElement(Icon, { name: "Bug", size: 14, "aria-hidden": true, className: "h-3.5 w-3.5 shrink-0" })
    );
    expect(html).toContain(chosen);
    expect(html).not.toContain("lucide-circle ");
    expect(html.indexOf(">Bug</span>")).toBeGreaterThan(html.indexOf("lucide-bug"));
    // The accessible name is still the control's label.
    expect(html).toContain('aria-label="Icon for Bug"');
  });

  it("the closed trigger shows the chosen colour's dot", () => {
    const html = trigger(
      [
        { value: "gray", label: "gray", swatch: "gray" },
        { value: "red", label: "red", swatch: "red" },
      ],
      "red"
    );
    expect(html).toContain('data-swatch="red"');
    expect(html).not.toContain('data-swatch="gray"');
  });

  it("the closed trigger of a plain list carries no mark, as before", () => {
    const html = trigger([{ value: "a", label: "A" }], "a");
    // Only the arrow glyph.
    expect(html.match(/<svg/g)?.length).toBe(1);
    expect(html).not.toContain("data-swatch");
  });
});

/**
 * (7) Task 2299: one Escape on an open list closes the list, never the task
 * panel or the dialog around it.
 *
 * The panel closes on Escape from its `onKeyDown`, and the Projects page
 * closes it from a `window` listener. Before the fix, one Escape on an open
 * Status list closed the list AND the panel. `claimEscape` is the rule, and
 * these tests hold it with a fake event that records each call. Only a real
 * browser shows how far the stop reaches. `e2e/projects-select-escape.spec.ts`
 * holds that part.
 */
describe("(7) Escape on an open list closes the list only (task 2299)", () => {
  const press = (key: string) => {
    const calls: string[] = [];
    const event = {
      key,
      preventDefault: () => void calls.push("preventDefault"),
      stopPropagation: () => void calls.push("stopPropagation"),
    };
    return { calls, event };
  };

  it("an open list takes Escape, and stops it there", () => {
    const { calls, event } = press("Escape");
    expect(claimEscape(event, true)).toBe(true);
    expect(calls).toEqual(["preventDefault", "stopPropagation"]);
  });

  it("a closed list lets Escape through, so the next one closes the panel", () => {
    const { calls, event } = press("Escape");
    expect(claimEscape(event, false)).toBe(false);
    expect(calls).toEqual([]);
  });

  it("any other key passes, open or not", () => {
    for (const key of ["Enter", "Tab", "ArrowDown", "Esc", "escape"]) {
      const { calls, event } = press(key);
      expect(claimEscape(event, true)).toBe(false);
      expect(calls).toEqual([]);
    }
  });

  const source = async (rel: string) => {
    const { readFileSync } = await import("node:fs");
    const { fileURLToPath } = await import("node:url");
    return readFileSync(fileURLToPath(new URL(rel, import.meta.url)), "utf-8");
  };

  it("the root wrapper takes a key from inside the control, the portalled list too", async () => {
    const text = await source("./SelectButton.tsx");
    const root = text.match(/<div\s+ref=\{root\}[\s\S]*?>\s*<button/)?.[0] ?? "";
    expect(root).toContain("onKeyDown=");
    expect(root).toContain("claimEscape(event, open)");
  });

  it("the document listener takes a key from elsewhere, and stops it too", async () => {
    const text = await source("./SelectButton.tsx");
    const listener = text.match(/const onKey = \(event: KeyboardEvent\) => \{[\s\S]*?\n {4}\};/)?.[0] ?? "";
    expect(listener).toContain("claimEscape(event, true)");
  });

  it("the tag list of the task panel takes Escape only while it is on screen", async () => {
    const text = await source("../../app/projects/components/TagPicker.tsx");
    expect(text).toContain("claimEscape(e, listShown)");
    expect(text).toContain("open={listShown}");
  });
});
