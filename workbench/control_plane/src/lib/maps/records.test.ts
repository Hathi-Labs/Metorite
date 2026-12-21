/**
 * The card of the chat and the CRM Map layout share the look of a record (STU-MAPS MAPS-1b-i,
 * task 6256, done-when 12).
 *
 * The owner asked on 2026-12-13 that the chat map reuses "the map that even the CRM is used
 * for". So `colorOf` and `isApproximate` have ONE home, `records.ts`, and both draw paths read
 * it. This file fails when one of them takes its own copy, or when a pin of the card and the same
 * pin of the CRM layout get two colours.
 */
import { readFileSync } from "node:fs";
import { join } from "node:path";
import { fileURLToPath } from "node:url";

import { describe, expect, it } from "vitest";

import { toMarker, type MapPointWire } from "@/app/crm/lib/map";
import { THEME } from "@/lib/theme/themes";

import { cardColorBy, mapCardOf } from "./card";
import { markerData } from "./layers";
import { mapPalette, pointColor } from "./paint";
import { RECORD_ENTITIES, colorOf, isApproximate } from "./records";
import type { MapToken } from "./types";

const SRC = fileURLToPath(new URL("../..", import.meta.url));
const read = (rel: string) => readFileSync(join(SRC, rel), "utf8");

function palette(mode: "light" | "dark") {
  const c = THEME.colors[mode] as unknown as Record<string, string>;
  const camel = (name: string) => name.replace(/-([a-z])/g, (_, x: string) => x.toUpperCase());
  return mapPalette((name: MapToken) => c[name] ?? c[camel(name)]);
}

const POINT: MapPointWire = {
  id: "a", name: "Kaveri Foods", lat: 12.97, lng: 77.59, precision: "city", kind: "won", status_id: null,
  owner: "ravi@x.test",
};

describe("one home for the look of a record", () => {
  it("the rules", () => {
    expect(colorOf("deals")).toEqual({ key: "kind", scale: "status" });
    expect(colorOf("leads")).toEqual({ key: "kind", scale: "status" });
    expect(colorOf("contacts")).toEqual({ key: "ownerRank", scale: "rank", fallback: "owner" });
    expect(colorOf("organizations")).toEqual({ key: "ownerRank", scale: "rank", fallback: "owner" });
    expect(isApproximate("pin")).toBe(false);
    expect(isApproximate("city")).toBe(true);
    expect(isApproximate(null)).toBe(true);
  });

  it("the CRM layout and the card import the rules from here, and keep no copy", () => {
    const layout = read("app/crm/components/MapLayout.tsx");
    const crmLib = read("app/crm/lib/map.ts");
    const card = read("lib/maps/card.ts");
    expect(layout).toMatch(/import \{ colorOf, isApproximate \} from "@\/lib\/maps\/records";/);
    expect(crmLib).toMatch(/import \{ isApproximate \} from "@\/lib\/maps\/records";/);
    expect(card).toMatch(/from "\.\/records";/);
    for (const [name, src] of [["MapLayout.tsx", layout], ["map.ts", crmLib], ["card.ts", card]]) {
      expect(src, name).not.toMatch(/function (colorOf|isApproximate)\b/);
    }
  });

  it("a pin of the card and the same pin of the CRM layout draw one colour, in each mode", () => {
    for (const mode of ["light", "dark"] as const) {
      const p = palette(mode);
      for (const entity of RECORD_ENTITIES) {
        const crm = toMarker({ ...POINT, owner_rank: 2 })!;
        const card = mapCardOf({
          id: "c", entity, markers: [{ id: "a", lat: 12.97, lng: 77.59, label: "Kaveri Foods",
            approximate: true, props: { kind: "won", owner: "ravi@x.test", ownerRank: "2" } }],
        })!;
        const crmColour = pointColor(crm, colorOf(entity), p);
        expect(pointColor(card.markers[0], cardColorBy(card), p), `${mode} ${entity}`).toBe(crmColour);
        // The hollow ring of an approximate point is the same feature in both.
        const a = markerData([crm], colorOf(entity), p).features[0].properties;
        const b = markerData(card.markers, cardColorBy(card), p).features[0].properties;
        expect(b, `${mode} ${entity}`).toEqual(a);
      }
    }
  });
});

describe("a card with no rank paints as before ranks (CRX 11d-d)", () => {
  it("takes the hash of the owner, never grey", () => {
    for (const mode of ["light", "dark"] as const) {
      const p = palette(mode);
      for (const entity of ["contacts", "organizations"] as const) {
        const card = mapCardOf({
          id: "c", entity, markers: [{ id: "a", lat: 12.97, lng: 77.59, props: { kind: "", owner: "ravi@x.test" } }],
        })!;
        const main = pointColor(card.markers[0], { key: "owner", scale: "category" }, p);
        expect(pointColor(card.markers[0], cardColorBy(card), p), `${mode} ${entity}`).toBe(main);
        expect(main).not.toBe(p.token("muted-foreground"));
      }
    }
  });

  it("an owner with a rank takes the slot of the rank, and a point with neither is grey", () => {
    const p = palette("light");
    const by = colorOf("contacts");
    const ranked = { id: "a", lat: 1, lng: 1, props: { owner: "ravi@x.test", ownerRank: "0" } };
    expect(pointColor(ranked, by, p)).toBe(p.token("cat-1"));
    expect(pointColor({ id: "b", lat: 1, lng: 1, props: { owner: "" } }, by, p)).toBe(p.token("muted-foreground"));
  });
});

describe("the chat loads the map part only for a card (D2)", () => {
  it("MessageBubble imports the card with next/dynamic, never at the top", () => {
    const bubble = read("components/MessageBubble.tsx");
    expect(bubble).toMatch(/dynamic\(\(\) => import\("@\/components\/maps\/MapToolCard"\), \{\s*ssr: false,/);
    // Fix round 1 (P2-8): a placeholder of the card's height while the code loads. Fix round 2 (P3):
    // the height of a real card, from the one constant (e2e "the space that the chat keeps").
    expect(bubble).toMatch(
      /loading: \(\) => \(\s*<div className="mt-3 min-w-0" data-map-card-loading="" style=\{\{ height: MAP_CARD_SLOT_PX \}\}>\s*<Skeleton className="h-full w-full" \/>/);
    expect(bubble).toMatch(/^import \{ hasMapCard, MAP_CARD_SLOT_PX \} from "@\/lib\/maps\/card";$/m);
    expect(read("components/maps/MapToolCard.tsx")).toContain("height={MAP_CARD_HEIGHT}");
    expect(bubble).not.toMatch(/^import .*(MapToolCard|ui\/MapView)/m);
  });
});

describe("the map card draws once (D2)", () => {
  it("the fold of other events never shows the map_card event again as data", () => {
    const panel = read("components/GenerativeUIPanel.tsx");
    const hidden = panel.slice(panel.indexOf("const PANEL_HIDDEN_EVENTS"), panel.indexOf("]);", panel.indexOf("const PANEL_HIDDEN_EVENTS")));
    expect(hidden).toContain('"map_card"');
  });
});

describe("a pin of a stage draws in the hue of its stage, in the card and in the CRM (fix round 1, P2-6)", () => {
  it("one stage, one colour", async () => {
    const { stageHue } = await import("@/app/crm/lib/board");
    for (const mode of ["light", "dark"] as const) {
      const p = palette(mode);
      for (const stage of [{ color: "violet", type: "open", name: "Proposal" }, { color: "gray", type: "won", name: "Closed" }]) {
        const point: MapPointWire = { ...POINT, kind: stage.type, status_id: "s1" };
        const crm = toMarker(point, () => stageHue(stage as never, "native"))!;
        const card = mapCardOf({
          id: "c", entity: "deals",
          markers: [{ id: "a", lat: 12.97, lng: 77.59, props: { kind: stage.type, owner: "x" }, stage: { color: stage.color, name: stage.name } }],
        })!;
        expect(pointColor(card.markers[0], cardColorBy(card), p), `${mode} ${stage.name}`)
          .toBe(pointColor(crm, colorOf("deals"), p));
      }
    }
  });
});
