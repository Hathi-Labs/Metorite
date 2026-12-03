/**
 * STU-REL-R2 fence: a relation to a record shows the words of the record, and never its id.
 *
 * The door answers `names` beside a get and a list (REL-R1). A named record shows its title, a
 * null name shows "Restricted", and a door with no `names` shows "Linked record". A CRM core target and
 * its alias `crm.account` read the CRM name of REL-R4a (REL-R4b). Each other dotted target reads
 * "Linked record", also when `names` holds its id.
 * Each surface that words a record value is drawn here: the Table (plain and with inline edit), the
 * sheet grid, the chat records card, the Board, the Gallery, the Tree, the Calendar, the Detail,
 * the record titles and the form.
 *
 * Mutations (each was run, and each turned this file red):
 * M1. Word a relation by `v.id` in `scalarText`: the surface cases fail.
 * M2. Drop the third argument of `gridData` in `StudioTable`: "the Table with inline edit".
 * M3. Drop the names in `capRows`: "the chat records card".
 * M4. Join the pages of the workflow picker with the names of the last page only: "keeps the names".
 * M5 (REL-R4b). `relationText` drops the CRM list and refuses each dotted target: the CRM cases fail.
 * M6 (REL-R4b). `crmTargetOf` takes each dotted target: "keeps Linked record for crm.organization".
 * M7 (REL-R4b). `blocks.ts` imports `draftProblems.ts`: "reads the closed lists from a module".
 */
import { createElement, type ReactElement } from "react";
import { renderToStaticMarkup } from "react-dom/server";
import { readFileSync } from "node:fs";
import { beforeEach, describe, expect, it, vi } from "vitest";

const buttons = vi.hoisted(() => [] as Record<string, unknown>[]);

vi.mock("@/components/ui/Button", async (original) => {
  const real = await original<typeof import("@/components/ui/Button")>();
  const react = await import("react");
  const Spy = (props: Record<string, unknown>) => {
    buttons.push(props);
    return react.createElement(real.default as never, props);
  };
  return { ...real, default: Spy };
});

import { recordOptions } from "@/app/workflows/lib/studioWrite";
import GenerativeUINode from "@/components/GenerativeUINode";
import { clearAll, put } from "@/lib/dataCache";
import {
  LINKED_RECORD, RESTRICTED_RECORD, displayValue, joinLinks, relationIds, relationText, splitLinks, tableBlock,
} from "@/lib/studio/blocks";
import { StudioDataContext } from "@/lib/studio/dataContext";
import { type Row, type StudioDataDoor, gridData, joinPages, mergeNames, moreLine, rowsMeta, sourceKey, withMeta } from "@/lib/studio/dataDoor";
import type { FieldSpec } from "@/lib/studio/fieldCheck";
import { checkForm, initialDrafts, storedLinks } from "@/lib/studio/formModel";
import { recordTitle } from "@/lib/studio/packagePreview";
import { capRows, MAX_RECORD_ROWS } from "@/lib/studio/recordsCard";
import { boardBlock } from "@/lib/studio/boardModel";
import { DEFAULT_MODE, periodSource } from "@/lib/studio/calendarWindow";
import { galleryBlock } from "@/lib/studio/galleryModel";

import { StudioDetail } from "./StudioDetail";
import StudioForm, { FormView, MORE_LINKS_HINT, UNLINK_WARNING } from "./StudioForm";
import { StudioTreeView } from "./StudioTree";
import StudioCalendar from "./StudioCalendar";

const NAMED = "11111111-aaaa-4aaa-8aaa-111111111111";
const HIDDEN = "22222222-bbbb-4bbb-8bbb-222222222222";
const BARE = "33333333-cccc-4ccc-8ccc-333333333333";
const CORE = "44444444-dddd-4ddd-8ddd-444444444444";
const IDS = [NAMED, HIDDEN, BARE, CORE];
const NAMES = { [NAMED]: "Acme Plant", [HIDDEN]: null, [BARE]: BARE };
/** REL-R4b. The names of a read with STUDIO_CORE_NAMES_ORGS on: the door names the CRM id too. */
const CRM_NAMES = { ...NAMES, [CORE]: "Tata Steel" };

const CUSTOMER: FieldSpec = { key: "customer", type: "relation", label: "Customer", to: "customer" };
const SITES: FieldSpec = { key: "sites", type: "relation", label: "Sites", to: "site", many: true };
const OWNER: FieldSpec = { key: "account", type: "relation", label: "Account", to: "crm.company" };
const TITLE: FieldSpec = { key: "title", type: "text", label: "Title" };
const STATUS: FieldSpec = { key: "status", type: "select", label: "Status", options: ["Open"] };
const FIELDS = [TITLE, CUSTOMER, SITES, OWNER, STATUS];
const ROW: Row = {
  id: "r1", title: "Install the press", status: "Open",
  customer: { id: NAMED }, sites: [{ id: HIDDEN }, { id: BARE }], account: { id: CORE },
};
const named = () => withMeta([{ ...ROW }], { names: NAMES });

const noId = (html: string) => {
  for (const id of IDS) expect(html).not.toContain(id);
};

const door: StudioDataDoor = { scope: "rel:live", read: async () => [], run: async () => ({ ok: true }) };
const source = { action: "object:visit.list" };
const drawNode = (spec: object, rows: Row[]) => {
  put<Row[]>(sourceKey(door, source), rows);
  return renderToStaticMarkup(createElement(StudioDataContext.Provider, { value: door },
    createElement(GenerativeUINode, { spec: spec as never, onAction: () => {} })));
};

beforeEach(() => {
  clearAll();
  buttons.length = 0;
});

describe("the words of a relation", () => {
  it("shows the title, Restricted for a null, and Linked record for the rest", () => {
    expect(relationText(CUSTOMER, NAMED, NAMES)).toBe("Acme Plant");
    expect(relationText(CUSTOMER, HIDDEN, NAMES)).toBe(RESTRICTED_RECORD);
    expect(RESTRICTED_RECORD).toBe("Restricted");
    expect(LINKED_RECORD).toBe("Linked record");
    // The door names a record with no title text by its id, in any form of it.
    expect(relationText(CUSTOMER, BARE, NAMES)).toBe(LINKED_RECORD);
    expect(relationText(CUSTOMER, BARE.toUpperCase(), { [BARE.toUpperCase()]: BARE })).toBe(LINKED_RECORD);
    expect(relationText(CUSTOMER, CORE, NAMES)).toBe(LINKED_RECORD);
    expect(relationText(CUSTOMER, "constructor", NAMES)).toBe(LINKED_RECORD);
  });

  it("restricts nothing when the door gives no names", () => {
    expect(relationText(CUSTOMER, HIDDEN)).toBe(LINKED_RECORD);
    expect(displayValue(SITES, ROW.sites)).toBe("Linked record, Linked record");
  });

  it("shows the CRM name of a CRM core target, as REL-R4a names it (REL-R4b)", () => {
    expect(relationText(OWNER, NAMED, NAMES)).toBe("Acme Plant");
  });

  it.each(["crm.lead", "crm.contact", "crm.company", "crm.deal", "crm.account"])(
    "words a link to %s by the names of the door", (to) => {
      const f: FieldSpec = { key: "k", type: "relation", to };
      expect(relationText(f, CORE, CRM_NAMES)).toBe("Tata Steel");
      expect(relationText(f, HIDDEN, CRM_NAMES)).toBe(RESTRICTED_RECORD);
      // The flag is off, so the door gives the id no key.
      expect(relationText(f, CORE, NAMES)).toBe(LINKED_RECORD);
      expect(relationText(f, CORE)).toBe(LINKED_RECORD);
      // The server word of a CRM record with no name stays.
      expect(relationText(f, CORE, { [CORE]: "(untitled)" })).toBe("(untitled)");
      expect(relationText(f, CORE, { [CORE]: CORE })).toBe(LINKED_RECORD);
    });

  it.each(["crm.organization", "crm.product", "crm.widget", "projects.foo"])(
    "keeps Linked record for %s, also when names holds the id", (to) => {
      const f: FieldSpec = { key: "k", type: "relation", to };
      expect(relationText(f, CORE, CRM_NAMES)).toBe(LINKED_RECORD);
      expect(relationText(f, HIDDEN, CRM_NAMES)).toBe(LINKED_RECORD);
    });

  it("words a bare object of this app as before", () => {
    for (const to of ["customer", "task", "person"]) {
      const f: FieldSpec = { key: "k", type: "relation", to };
      expect(relationText(f, NAMED, NAMES)).toBe("Acme Plant");
      expect(relationText(f, HIDDEN, NAMES)).toBe(RESTRICTED_RECORD);
      expect(relationText(f, CORE, NAMES)).toBe(LINKED_RECORD);
    }
  });

  it("reads the closed lists from a module with no import, never from draftProblems", () => {
    const read = (p: string) => readFileSync(new URL(`../../lib/studio/${p}`, import.meta.url), "utf8");
    const blocks = read("blocks.ts");
    expect(blocks).toContain('from "./coreTargets"');
    expect(blocks).not.toMatch(/from\s+["'][^"']*draftProblems["']/);
    expect(read("coreTargets.ts")).not.toMatch(/^\s*import\s/m);
    expect(read("draftProblems.ts")).toContain('from "./coreTargets"');
  });

  it("words many links, and an empty value as nothing", () => {
    expect(displayValue(SITES, ROW.sites, NAMES)).toBe("Restricted, Linked record");
    expect(displayValue(CUSTOMER, null, NAMES)).toBe("");
    expect(displayValue(CUSTOMER, { id: "" }, NAMES)).toBe("");
  });
});

describe("each surface words a relation", () => {
  const words = (html: string) => {
    expect(html).toContain("Acme Plant");
    expect(html).toContain("Restricted");
    expect(html).toContain("Linked record");
    noId(html);
  };

  it("the Table", () => {
    words(drawNode(tableBlock(FIELDS, source), named()));
  });

  it("the Table with inline edit", () => {
    words(drawNode(tableBlock(FIELDS, source, undefined, { editable: true }), named()));
  });

  it("the grid of a new row list takes the names of the read, as the sheet does", () => {
    const grid = gridData({ fields: FIELDS }, [{ ...ROW }], NAMES);
    expect(JSON.stringify((grid.rows as { cells: string[] }[])[0].cells)).toContain("Acme Plant");
    const sheet = readFileSync(new URL("./StudioSheet.tsx", import.meta.url), "utf8");
    expect(sheet).toContain("rowsMeta(stored.data)?.names");
    expect(sheet).toContain("STATE_FIELD] }, rows, names)");
  });

  it("the chat records card keeps the names when it cuts the rows", () => {
    const many = Array.from({ length: MAX_RECORD_ROWS + 3 }, (_, i) => ({ ...ROW, id: `r${i}` }));
    const cut = capRows(withMeta(many, { names: NAMES }));
    expect(cut).toHaveLength(MAX_RECORD_ROWS);
    expect(rowsMeta(cut)).toEqual({ atLeast: MAX_RECORD_ROWS + 3, names: NAMES });
    words(drawNode(tableBlock(FIELDS, source), cut));
  });

  it("the Board: the card fields and a relation title", () => {
    const board = boardBlock({ fields: FIELDS, groupBy: "status", titleField: "title", cardFields: ["customer", "sites", "account"] }, source);
    words(drawNode(board, named()));
    const titled = boardBlock({ fields: FIELDS, groupBy: "status", titleField: "customer", cardFields: [] }, source);
    const html = drawNode(titled, named());
    expect(html).toContain("Acme Plant, in Open");
    noId(html);
  });

  it("the Gallery: the card fields and a relation title", () => {
    const gallery = galleryBlock({ fields: FIELDS, titleField: "customer", cardFields: ["sites", "account"] }, source);
    words(drawNode(gallery, named()));
  });

  it("the Tree: a tree read gives no names, so a relation reads Linked record", () => {
    const model = {
      kind: "tree" as const, title: "Tree", object: "visit", field: "parent", labelField: "title",
      metaFields: [CUSTOMER], source: { action: "object:visit.tree", args: {} }, canMove: false, update: null,
    };
    const html = renderToStaticMarkup(createElement(StudioTreeView, { model, rows: [{ ...ROW }], door: null }));
    expect(html).toContain("Linked record");
    expect(html).not.toContain("Restricted");
    noId(html);
  });

  it("the Calendar: a relation title", () => {
    const model = {
      kind: "calendar" as const, object: "visit", start: "day", startType: "date" as const, end: null,
      titleField: "customer", titleRelation: CUSTOMER, source: { action: "object:visit.list", args: { limit: 100 } },
      openBase: null, title: "Visits",
    };
    const now = new Date(2026, 10, 15);
    const read = periodSource(model.source, model.start, model.startType, DEFAULT_MODE, now);
    put<Row[]>(sourceKey(door, read), withMeta([{ ...ROW, day: "2026-11-10" }], { names: NAMES }));
    const html = renderToStaticMarkup(createElement(StudioCalendar, { model, door, now }));
    expect(html).toContain("Acme Plant");
    expect(html).not.toContain("Untitled");
    noId(html);
  });

  it("the Detail", () => {
    words(renderToStaticMarkup(createElement(StudioDetail, { fields: FIELDS, record: ROW, names: NAMES })));
    const bare = renderToStaticMarkup(createElement(StudioDetail, { fields: FIELDS, record: ROW }));
    expect(bare).toContain("Linked record");
    expect(bare).not.toContain("Restricted");
    noId(bare);
  });
});

describe("the CRM name of a core relation (REL-R4b)", () => {
  // The four places of the Done when. With the flag on the door names the CRM id. With it off it does not.
  const on = (html: string) => {
    expect(html).toContain("Tata Steel");
    noId(html);
  };
  const off = (html: string) => {
    expect(html).not.toContain("Tata Steel");
    expect(html).toContain("Linked record");
    noId(html);
  };

  it("the Table", () => {
    on(drawNode(tableBlock(FIELDS, source), withMeta([{ ...ROW }], { names: CRM_NAMES })));
    clearAll();
    off(drawNode(tableBlock([TITLE, OWNER], source), named()));
  });

  it("the Detail", () => {
    on(renderToStaticMarkup(createElement(StudioDetail, { fields: FIELDS, record: ROW, names: CRM_NAMES })));
    off(renderToStaticMarkup(createElement(StudioDetail, { fields: [TITLE, OWNER], record: ROW, names: NAMES })));
  });

  it("the record title, also through the alias crm.account", () => {
    expect(recordTitle([OWNER], ROW, CRM_NAMES)).toBe("Tata Steel");
    expect(recordTitle([{ ...OWNER, to: "crm.account" }], ROW, CRM_NAMES)).toBe("Tata Steel");
    expect(recordTitle([OWNER], { id: "r2", account: { id: HIDDEN } }, CRM_NAMES)).toBe("Restricted");
    expect(recordTitle([{ ...OWNER, to: "crm.organization" }], ROW, CRM_NAMES)).toBe("Linked record");
  });
});

describe("the record title", () => {
  const fields = [CUSTOMER, { key: "n", type: "number" } as FieldSpec];

  it("takes the name of the linked record when a relation names the record", () => {
    expect(recordTitle(fields, ROW, NAMES)).toBe("Acme Plant");
    expect(recordTitle(fields, { id: "r2", customer: { id: HIDDEN } }, NAMES)).toBe("Restricted");
    expect(recordTitle(fields, ROW)).toBe("Linked record");
    expect(recordTitle([OWNER], ROW, NAMES)).toBe("Linked record");
  });

  it("falls back to the id of the record itself when the title holds nothing", () => {
    expect(recordTitle(fields, { id: "r9" }, NAMES)).toBe("r9");
    expect(recordTitle([TITLE], ROW, NAMES)).toBe("Install the press");
  });
});

describe("the names of several pages", () => {
  it("keeps the names of every page, and the paging facts of the last", () => {
    const first = withMeta([{ id: "a" }], { total: 3, names: { [NAMED]: "Acme Plant" } });
    const second = withMeta([{ id: "b" }], { total: 4, names: { [HIDDEN]: "Depot" } });
    const both = joinPages(first, second);
    expect(both.map((r) => r.id)).toEqual(["a", "b"]);
    expect(rowsMeta(both)).toEqual({ total: 4, names: { [NAMED]: "Acme Plant", [HIDDEN]: "Depot" } });
    expect(moreLine(both)).toBe("Showing the first 2 of 4 records.");
    // The next page loads: the earlier names stay.
    expect(rowsMeta(joinPages(both, []))?.names).toEqual({ [NAMED]: "Acme Plant", [HIDDEN]: "Depot" });
  });

  it("keeps a title over a null of another page, and takes the later title", () => {
    expect(mergeNames({ x: "Old", y: null }, undefined, { x: null, y: "Seen" })).toEqual({ x: "Old", y: "Seen" });
    expect(mergeNames({ x: "Old" }, { x: "New" })).toEqual({ x: "New" });
    expect(mergeNames(undefined, undefined)).toBeUndefined();
    expect(rowsMeta(joinPages([{ id: "a" }], [{ id: "b" }]))).toBeNull();
  });

  it("names a record of an earlier page in the picker", () => {
    const first = withMeta([{ id: "a", customer: { id: NAMED } }], { names: { [NAMED]: "Acme Plant" } });
    const second = withMeta([{ id: "b", customer: { id: HIDDEN } }], { names: { [HIDDEN]: null } });
    const loaded = joinPages(first, second);
    const options = recordOptions([CUSTOMER], loaded, "", null, rowsMeta(loaded)?.names);
    expect(options.map((o) => o.label)).toEqual(["Acme Plant", "Restricted"]);
    const form = readFileSync(
      new URL("../../app/workflows/components/StudioWriteForm.tsx", import.meta.url), "utf8");
    expect(form).toContain("joinPages(earlier, page.data ?? [])");
    expect(form).toContain("rowsMeta(loaded)?.names");
  });
});

describe("a relation in the form", () => {
  const form = (initial?: Record<string, unknown>, names?: Record<string, string | null>) =>
    renderToStaticMarkup(createElement(StudioForm, {
      fields: [CUSTOMER, SITES, OWNER], door, action: "object:visit.update", initial, names,
    }));

  it("names each stored link, and shows no id", () => {
    const html = form(ROW, CRM_NAMES);
    expect(html).toContain('aria-label="Customer: Acme Plant"');
    expect(html).toContain(">Acme Plant</div>"); // text that wraps, not a read-only input
    expect(html).toContain('aria-label="Account: Tata Steel"'); // the CRM core target (REL-R4b)
    expect(html).toContain(">Tata Steel</div>");
    expect(html).toContain("Restricted");
    expect(html).toContain('aria-label="Change Customer"');
    // The button reads out the current name, and the name takes the house focus ring.
    expect(html).toMatch(/aria-label="Change Customer" aria-describedby="[^"]+-customer"/);
    expect(html).toContain('class="cc-link ');
    expect(html).toContain('aria-label="Remove link 1, Restricted"');
    expect(html).toContain(MORE_LINKS_HINT);
    expect(html).not.toContain("The id of the linked record");
    noId(html);
  });

  it("words the CRM link Linked record when the door does not name it (the flag is off)", () => {
    const html = form(ROW, NAMES);
    expect(html).toContain('aria-label="Account: Linked record"');
    expect(html).not.toContain("Tata Steel");
    noId(html);
  });

  it("shows Linked record, and no Restricted, with no names", () => {
    const html = form(ROW);
    expect(html).toContain("Linked record");
    expect(html).not.toContain("Restricted");
    noId(html);
  });

  it("keeps the plain input on a new record", () => {
    const html = form();
    expect(html).toContain("The id of the linked record");
    expect(html).not.toContain("data-linked-record");
  });

  it("saves the stored ids when nothing changed", () => {
    const fields = [CUSTOMER, SITES, OWNER];
    const out = checkForm(fields, initialDrafts(fields, ROW), ROW);
    expect(out.ok && out.value).toMatchObject({ customer: { id: NAMED }, sites: [{ id: HIDDEN }, { id: BARE }] });
  });

  it("knows the links of the open and of now, so a later read shows no id", () => {
    const links = storedLinks([CUSTOMER, TITLE], { customer: { id: HIDDEN } }, { customer: { id: NAMED } });
    expect([...links.customer.known].sort()).toEqual([NAMED, HIDDEN].sort());
    expect(links.customer.stored).toEqual([HIDDEN]);
    expect(links.title).toBeUndefined();
    expect(storedLinks([CUSTOMER], {})).toEqual({});
    expect(relationIds([{ id: NAMED }, null, { id: "" }])).toEqual([NAMED]);
  });

  it("splits a draft into the stored links and the typed lines, and joins them again", () => {
    const known = new Set([NAMED, HIDDEN]);
    for (const typed of ["", "abc", "abc\n", "\n", "abc\ndef"]) {
      const draft = joinLinks([NAMED, HIDDEN], typed);
      expect(splitLinks(draft, known)).toEqual({ kept: [NAMED, HIDDEN], typed });
    }
    expect(splitLinks("", known)).toEqual({ kept: [], typed: "" });
    expect(joinLinks([], "")).toBe("");
  });

  const view = (draft: Record<string, string>, onDraft: (k: string, d: unknown) => void, fields = [CUSTOMER]): ReactElement =>
    createElement(FormView, {
      fields, drafts: draft, errors: {}, formId: "f", names: NAMES,
      links: storedLinks(fields, ROW), onDraft, onBlur: () => {}, onSubmit: () => {},
    });
  const press = (match: (p: Record<string, unknown>) => boolean) =>
    (buttons.find(match)!.onClick as () => void)();

  it("Change empties the draft, and Keep the current link puts it back", () => {
    const onDraft = vi.fn();
    renderToStaticMarkup(view({ customer: NAMED }, onDraft));
    press((p) => p["aria-label"] === "Change Customer");
    expect(onDraft).toHaveBeenLastCalledWith("customer", "");
    buttons.length = 0;
    const html = renderToStaticMarkup(view({ customer: "" }, onDraft));
    expect(html).toContain("The id of the linked record");
    expect(html).toContain("Keep the current link");
    noId(html);
    press((p) => p.children === "Keep the current link");
    expect(onDraft).toHaveBeenLastCalledWith("customer", NAMED);
  });

  it("warns before a save of the empty box removes the link", () => {
    const render = (draft: string, fields = [CUSTOMER]) =>
      renderToStaticMarkup(view({ customer: draft }, () => {}, fields));
    expect(render("")).toContain(UNLINK_WARNING);
    expect(render("")).toContain('aria-describedby="f-customer-unlink"');
    expect(render(NAMED)).not.toContain(UNLINK_WARNING); // the link is kept
    expect(render("abc")).not.toContain(UNLINK_WARNING); // a new link is typed
    expect(render("", [{ ...CUSTOMER, required: true }])).not.toContain(UNLINK_WARNING); // the save refuses it
  });

  it("removes one of many links, and puts the stored links back", () => {
    const onDraft = vi.fn();
    renderToStaticMarkup(view({ sites: `${HIDDEN}\n${BARE}\nabc` }, onDraft, [SITES]));
    press((p) => p["aria-label"] === "Remove link 1, Restricted");
    expect(onDraft).toHaveBeenLastCalledWith("sites", `${BARE}\nabc`);
    buttons.length = 0;
    const html = renderToStaticMarkup(view({ sites: "abc" }, onDraft, [SITES]));
    expect(html).toContain(">abc</textarea>");
    noId(html);
    press((p) => p.children === "Keep the current links");
    expect(onDraft).toHaveBeenLastCalledWith("sites", `${HIDDEN}\n${BARE}\nabc`);
  });
});

