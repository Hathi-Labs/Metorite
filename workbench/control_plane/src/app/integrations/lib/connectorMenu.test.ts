// LNK-4: the Add-menu entry shows only when the server says the flag holds
// the org. A source scan of page.tsx, because the page has no DOM test.
import { readFileSync } from "node:fs";
import { join } from "node:path";
import { describe, expect, it } from "vitest";

const page = readFileSync(join(__dirname, "../page.tsx"), "utf-8");

describe("the Pair a local connector entry of the Add menu", () => {
  it("sits behind the flag signal of the server", () => {
    const at = page.indexOf('label: "Pair a local connector"');
    expect(at).toBeGreaterThan(-1);
    const before = page.slice(Math.max(0, at - 400), at);
    expect(before).toMatch(/linkOn/);
    expect(before).toMatch(/\? \[/);
  });
  it("reads the flag from the connections read, and a failure reads as off", () => {
    expect(page).toMatch(/useCachedResource\([^)]*getLinkConnectorsFlag/);
    expect(page).toMatch(/const linkOn = [^;]*=== true/);
  });
  it("passes the rows to the dialog, so a name clash shows", () => {
    expect(page).toMatch(/<ConnectorPairModal[\s\S]*?rows=\{/);
  });
});
