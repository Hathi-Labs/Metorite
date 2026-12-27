// The "Claude cloud" block of the AI agents view (CLD-3b), and its client calls.
//
// Mutations, each one red here:
// - read a missing `cloud_places` key as `[]`: "absent key";
// - draw the block with no key: the source case;
// - let a failed add read as added: "throws".
import { readFileSync } from "node:fs";
import { join } from "node:path";
import { createElement } from "react";
import { renderToStaticMarkup } from "react-dom/server";
import { afterEach, describe, expect, it, vi } from "vitest";

import { CLOUD_PLACE_COPY, addCloudPlace, agentClients, listMyAgents, removeCloudPlace, type CloudPlaceRow } from "../lib/agents";
import ClaudeCloudPlace from "./ClaudeCloudPlace";

const PLACE: CloudPlaceRow = {
  cloud_place_id: "cp-1",
  name: "Claude cloud",
  detail: "Your Claude plan, opens on claude.ai",
  kind: "claude_cloud",
  starts_text: "You press send",
};
const draw = (places: CloudPlaceRow[]) =>
  renderToStaticMarkup(createElement(ClaudeCloudPlace, { places, onCopy: () => undefined }));

const stub = (body: unknown, status = 200) => {
  const mock = vi.fn(async (...args: [string, RequestInit?]) => {
    void args;
    return new Response(status === 204 ? null : JSON.stringify(body), { status });
  });
  vi.stubGlobal("fetch", mock);
  return mock;
};
afterEach(() => vi.unstubAllGlobals());

describe("the block", () => {
  it("shows the claude.ai steps and Add, with no place", () => {
    const html = draw([]);
    for (const step of agentClients().find((c) => c.id === "claude-ai")!.steps) expect(html).toContain(step.text);
    expect(html).toContain(CLOUD_PLACE_COPY.add);
    expect(html).not.toContain(`>${CLOUD_PLACE_COPY.remove}<`);
    expect(html).toContain('id="claude-cloud"');
  });

  it("says that it is added and offers Remove, with one", () => {
    const html = draw([PLACE]);
    expect(html).toContain(CLOUD_PLACE_COPY.added);
    expect(html).toContain(CLOUD_PLACE_COPY.remove);
    expect(html).not.toContain(CLOUD_PLACE_COPY.add);
  });

  it("draws only while the server sends the key", () => {
    const view = readFileSync(join(__dirname, "AgentsView.tsx"), "utf8");
    expect(view).toContain("{cloudPlaces ? <ClaudeCloudPlace places={cloudPlaces} onCopy={copyText} /> : null}");
    expect(view).toContain("const cloudPlaces = mine.data?.cloudPlaces;");
  });
});

describe("the calls", () => {
  it("an absent key gives no `cloudPlaces` at all, and an empty list gives an empty one", async () => {
    stub({ connections: [] });
    expect(await listMyAgents()).toEqual({ connections: [], changeAccess: false, quickStart: false });
    stub({ connections: [], cloud_places: [] });
    expect((await listMyAgents())?.cloudPlaces).toEqual([]);
    stub({ connections: [], cloud_places: [PLACE, { name: 5 }, null] });
    expect((await listMyAgents())?.cloudPlaces).toEqual([PLACE]);
  });

  it("adds with the kind only, and throws when the server refuses", async () => {
    const mock = stub({ cloud_place_id: "cp-1" }, 201);
    await addCloudPlace();
    expect(mock.mock.calls[0]).toMatchObject(["/api/agent-access/cloud-places", { method: "POST", body: '{"kind":"claude_cloud"}' }]);
    stub({}, 500);
    await expect(addCloudPlace()).rejects.toThrow(CLOUD_PLACE_COPY.addFailed);
  });

  it("removes by the id, and a 404 counts as removed", async () => {
    const mock = stub(null, 204);
    await removeCloudPlace("cp/1");
    expect(mock.mock.calls[0]).toMatchObject(["/api/agent-access/cloud-places/cp%2F1", { method: "DELETE" }]);
    stub({}, 404);
    await expect(removeCloudPlace("cp-1")).resolves.toBeUndefined();
    stub({}, 502);
    await expect(removeCloudPlace("cp-1")).rejects.toThrow(CLOUD_PLACE_COPY.removeFailed);
  });
});
