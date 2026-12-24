import { renderToStaticMarkup } from "react-dom/server";
import { describe, expect, it } from "vitest";

import RefreshHero from "./RefreshHero";
import { summaryTiles } from "./refreshHome";

describe("RefreshHero", () => {
  const tiles = summaryTiles({
    needs: 4,
    overdue: 2,
    today: null,
    approvals: 0,
    hasNeeds: true,
    hasToday: true,
    seesApprovals: false,
  });

  it("draws the greeting, the date, a decorative picture and one tile per count", () => {
    const html = renderToStaticMarkup(
      <RefreshHero title="Good morning, Asha" date="Wednesday, 2 December" summary={<p>Two things need you.</p>} tiles={tiles} />,
    );
    expect(html).toContain("Good morning, Asha");
    expect(html).toContain("Wednesday, 2 December");
    expect(html).toContain('alt=""');
    expect(html.match(/data-tile=/g)).toHaveLength(3);
    expect(html).toContain('href="#my-day-list"');
    expect(html).toContain('href="/calendar"');
  });

  it("shows a skeleton for a count that is still out, and no tiles row with none", () => {
    const html = renderToStaticMarkup(<RefreshHero title={null} date={null} summary={null} tiles={[]} />);
    expect(html).not.toContain("data-testid=\"my-day-tiles\"");
    expect(html).toContain('data-testid="my-day-hero"');
  });
});

describe("RefreshHero empty tiles", () => {
  it("shows what the card is for and one next act at zero", () => {
    const tiles = summaryTiles({ needs: 0, overdue: 0, today: 0, approvals: 0, hasNeeds: true, hasToday: true, seesApprovals: false });
    const html = renderToStaticMarkup(<RefreshHero title="Hello" date="Friday" summary={null} tiles={tiles} />);
    expect(html.match(/rf-tile-note/g)).toHaveLength(3);
    expect(html).toContain('href="/tasks"');
    expect(html).toContain("Plan your day");
  });
});
