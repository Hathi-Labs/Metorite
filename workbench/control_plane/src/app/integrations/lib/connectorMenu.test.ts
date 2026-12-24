// LNK-4: the Add-menu entry shows only when the server says the flag holds
// the org. A source scan of page.tsx, because the page has no DOM test.
import { readFileSync } from "node:fs";
import { join } from "node:path";
import { describe, expect, it } from "vitest";

const page = readFileSync(join(__dirname, "../page.tsx"), "utf-8");

describe("the Connect a computer entry of the Add menu", () => {
  it("sits behind the flag signal of the server", () => {
    const at = page.indexOf('label: "Connect a computer"');
    expect(at).toBeGreaterThan(-1);
    const before = page.slice(Math.max(0, at - 400), at);
    expect(before).toMatch(/linkOn/);
    expect(before).toMatch(/\? \[/);
  });
  it("reads the flag from the connections read, and only a true opens the entry", () => {
    expect(page).toMatch(/useCachedResource\([^)]*getLinkConnectorsFlag/);
    expect(page).toMatch(/const linkOn = [^;]*=== true/);
  });
  // CONN-10c (task 6331): a failed read hid the entry with no word.
  it("says so in the menu when the read failed, as a row that opens nothing", () => {
    expect(page).toMatch(/const linkFailed = [^;]*linkFlag\.error !== null/);
    expect(page).toMatch(/linkFailed \? \[\{ kind: "label" as const, label: api\.LINK_FLAG_FAILED \}\]/);
  });
  it("lets the reconnect link settle on a failed read too", () => {
    expect(page).toMatch(/linkFlag\.data !== undefined \|\| linkFlag\.error !== null/);
  });
  it("passes the rows to the dialog, so a name clash shows", () => {
    expect(page).toMatch(/<ConnectorPairModal[\s\S]*?rows=\{/);
  });
});
