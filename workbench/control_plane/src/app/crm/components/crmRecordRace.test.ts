// The page half of the record race (task 6070). The store half is in
// `../lib/storeRecordRace.test.ts`. A source fence, because the page needs a full app.

import { readFileSync } from "node:fs";
import { describe, expect, it } from "vitest";

const page = readFileSync(new URL("../page.tsx", import.meta.url), "utf-8");

describe("the record page and the race", () => {
  it("reloads a record only through the guarded refresh, except when the member opens one", () => {
    const calls = page.match(/store\.loadRecord\(/g) ?? [];
    // One call: the effect that follows the address.
    expect(calls).toHaveLength(1);
    expect(page).toMatch(/useEffect\(\(\) => \{\s*if \(view\.record\) store\.loadRecord\(/);
    expect(page.match(/store\.refreshRecord\(/g)?.length).toBeGreaterThanOrEqual(2);
  });

  it("changes a stage on the record page with one save, with no blank record", () => {
    const menu = page.slice(page.indexOf("onMoveStatus={"), page.indexOf("onLog={"));
    expect(menu).not.toMatch(/moveCard\(|moveDeal\(|loadRecord/);
    // The deal's own refusals are asked first: a lost reason and a required field.
    expect(menu).toContain("needsLostReason(");
    expect(menu).toContain("missingRequiredFields(");
    expect(menu).toContain("fromRecord: true");
    const confirm = page.slice(page.indexOf("if (pendingMove.fromRecord)"), page.indexOf("if (pendingMove.entity === \"leads\")"));
    expect(confirm).toContain("saveStage(pendingMove.entity, move.dealId");
    // After a good save the record is read again: the Timeline stage line and `ext_url`.
    expect(page).toMatch(/async function saveStage[^]*?if \(await store\.patchRecord\(entity, id, body\)\) await store\.refreshRecord\(entity, id\)/);
    expect(menu).toContain("void saveStage(entity, id, { status_id: statusId })");
  });

  it("never draws a record whose id is not the id in the address", () => {
    expect(page).toMatch(/const shownRecord =\s*view\.record && store\.record && sameId\(store\.record\.id, view\.record\.id\)/);
    expect(page).toContain("record={shownRecord}");
    expect(page).not.toContain("record={store.record}");
    expect(page).toContain("setConverting(shownRecord as unknown as Lead)");
  });

  it("shows a refusal in the card, as well as in the page banner", () => {
    const sheet = readFileSync(new URL("./RecordSheet.tsx", import.meta.url), "utf-8");
    expect(sheet).toContain("data-record-error");
    // It reads the words of its own record, and never the page's error.
    expect(sheet).toContain("useCrmStore((s) => s.recordRefusal)");
    expect(sheet).not.toContain("useCrmStore((s) => s.error)");
    expect(sheet).toContain("recordRefusal.key === recordKey(entity, id)");
    // A small X takes the strip away, because a phone has nothing else.
    expect(sheet).toMatch(/aria-label="Dismiss"[^]*?onClick=\{dismissRefusal\}/);
  });
});
