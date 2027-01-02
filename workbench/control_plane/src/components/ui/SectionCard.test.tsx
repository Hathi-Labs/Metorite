import { readFileSync } from "node:fs";
import { join } from "node:path";

import { renderToStaticMarkup } from "react-dom/server";
import { describe, expect, it } from "vitest";

import { SectionCard } from "./SectionCard";

const SRC = join(__dirname, "..", "..");
const read = (p: string) => readFileSync(join(SRC, p), "utf-8");

describe("SectionCard, the one section of a settings page (task 7095)", () => {
  it("takes its card from the shared class, and draws no line and no fill of its own", () => {
    const html = renderToStaticMarkup(<SectionCard title="Density" description="Help">x</SectionCard>);
    expect(html).toContain("page-card page-card-pad");
    expect(html).not.toMatch(/\bborder\b|\bbg-/);
    expect(html).toMatch(/<h2[^>]*>Density<\/h2>/);
  });

  it("takes the focus only where a link can land on it (task 7135)", () => {
    const anchor = renderToStaticMarkup(<SectionCard id="here" title="A">x</SectionCard>);
    expect(anchor).toMatch(/id="here" tabindex="-1"/);
    // An outline: a ring would take the place of the shadow of the card.
    expect(anchor).toContain("focus-visible:outline-2");
    expect(anchor).not.toContain("focus-visible:ring");
    const plain = renderToStaticMarkup(<SectionCard title="A">x</SectionCard>);
    expect(plain).not.toMatch(/tabindex|focus-visible/);
  });

  it("holds each section of the Appearance page, and of the Assistant and Notifications panes", () => {
    for (const f of ["appearance/page", "assistant/AssistantPane", "notifications/NotificationsPane"]) {
      expect(read(`app/settings/${f}.tsx`), f).toContain("<SectionCard");
      expect(read(`app/settings/${f}.tsx`), f).not.toMatch(/<section[\s>]/);
    }
    // No card inside the card (task 7320): rows and dividers only.
    expect(read("app/settings/notifications/NotificationsPane.tsx")).not.toMatch(/rounded-(lg|xl) border|bg-card/);
    expect(read("app/people/components/WhatsAppLinkSection.tsx")).toContain('className={manage ? "border-t border-border pt-3" :');
  });

  it("puts the task list and the task table on the shared card", () => {
    for (const f of ["TaskList", "TableView"]) {
      expect(read(`app/projects/components/${f}.tsx`), f).toContain("page-card page-card-gap");
    }
    // The list has two layouts, the table and the phone rows. Each has the card.
    expect(read("app/projects/components/TaskList.tsx").match(/page-card page-card-gap/g)).toHaveLength(2);
  });

  it("puts the timeline, the task inbox, a member page and the number format on it", () => {
    for (const f of ["app/projects/components/TimelineView.tsx", "app/tasks/components/InboxTable.tsx"]) {
      expect(read(f), f).toMatch(/page-card [^"`]*border border-border glass:border-\(color:--surface-edge\)/);
    }
    // The pinned column of the inbox has the fill of the card, on a phone too.
    expect(read("app/tasks/components/InboxTable.tsx")).toContain("glass:bg-(--page-card-solid)");
    for (const f of ["app/settings/members/[email]/page.tsx", "components/NumberFormatSettings.tsx"]) {
      expect(read(f), f).toMatch(/<SectionCard|page-card/);
    }
  });
});
