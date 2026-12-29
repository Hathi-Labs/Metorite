/**
 * Task 7137: My Day alone takes the refreshed layout. The real page is drawn
 * to HTML, with its reads faked, once for each flag state.
 */
import { renderToStaticMarkup } from "react-dom/server";
import { afterEach, describe, expect, it, vi } from "vitest";

const card = {
  signal_id: "s1",
  app: "tasks",
  kind: "overdue",
  folded: [],
  group: "needs_you",
  score: null,
  title: "Send the quote",
  why: null,
  at: null,
  href: "",
  acts: [],
};

vi.mock("next-auth/react", () => ({ useSession: () => ({ data: { user: { name: "Asha", email: "a@x.test" } } }) }));
vi.mock("@/components/AccessProvider", () => ({ useAccess: () => ({ access: { features: ["tasks", "projects"], is_admin: true }, loading: false }) }));
vi.mock("@/components/AppTopBar", () => ({ AppTopBar: () => null }));
vi.mock("@/app/tasks/components/UndoToast", () => ({ UndoToast: () => null }));
vi.mock("@/lib/useAssistantProfileEnabled", () => ({ useAssistantProfileEnabled: () => false }));
vi.mock("@/lib/useCachedResource", () => ({ useCachedResource: () => ({ data: undefined, loading: false, refreshing: false, error: null, refresh: () => {} }) }));
vi.mock("./AppLauncher", () => ({ default: () => null }));
vi.mock("./MyDayCapture", () => ({ default: () => null }));
vi.mock("./NowCard", () => ({ default: () => null }));
vi.mock("./TeamChatsCard", () => ({ default: () => null }));
vi.mock("./AiWaitingCard", () => ({ default: () => null, useAiWaiting: () => [] }));
vi.mock("./useMinute", () => ({ useMinute: () => new Date("2026-12-29T09:00:00") }));
vi.mock("./shellPrefs", () => ({ useShellPrefs: () => ({ enabled: false, loading: false, layout: {} }) }));
vi.mock("./useMyDayPeek", () => ({ useMyDayPeek: () => ({ peek: null, docked: false, panel: null, reader: null, columnRef: null, onClickCapture: undefined }) }));
vi.mock("./NeedsYouCard", () => ({ default: () => null, useNeedsYou: () => ({ items: [{ kind: "overdue" }], count: 1, loading: false, sources: {} }) }));
vi.mock("@/app/calendar/components/TodayCard", async (original) => ({
  ...(await original<typeof import("@/app/calendar/components/TodayCard")>()),
  useTodayItems: () => ({ data: [], loading: false, refresh: () => {} }),
}));
vi.mock("./FeedCard", async (original) => ({
  ...(await original<typeof import("./FeedCard")>()),
  useFeed: () => ({
    answer: { cards: [card], groups: [{ id: "needs_you", count: 1 }], handled: [], sources: {}, source_apps: {}, fetchedAt: 1, reminders_ahead: [], reminder_subjects: {} },
    loading: false,
    refreshing: false,
    error: null,
    refresh: () => {},
    marked: new Set(),
    errors: {},
    act: () => {},
    hidden: new Set(),
    menuErrors: {},
    menu: () => {},
    seen: () => {},
  }),
}));

async function draw(flags: Record<string, string>): Promise<string> {
  vi.stubEnv("NEXT_PUBLIC_MY_DAY_FEED", "1");
  vi.stubEnv("NEXT_PUBLIC_MY_DAY_REFRESH", "");
  vi.stubEnv("NEXT_PUBLIC_DESIGN_REFRESH", "");
  for (const [k, v] of Object.entries(flags)) vi.stubEnv(k, v);
  vi.resetModules();
  const { default: MyDay } = await import("./MyDayPage");
  return renderToStaticMarkup(<MyDay />);
}

afterEach(() => vi.unstubAllEnvs());

describe("My Day under NEXT_PUBLIC_MY_DAY_REFRESH alone", () => {
  it("draws the band, three tiles, the Overdue group and the calm Today card", async () => {
    const html = await draw({ NEXT_PUBLIC_MY_DAY_REFRESH: "1" });
    expect(html).toContain('data-testid="my-day-hero"');
    expect(html.match(/data-tile=/g)).toHaveLength(3);
    expect(html).toContain('data-feed-group="overdue"');
    expect(html).toContain("data-today-empty");
    expect(html).toContain("data-design-refresh");
  }, 60_000);

  it("draws the calm Today card in the cards layout too, with the feed off", async () => {
    const html = await draw({ NEXT_PUBLIC_MY_DAY_REFRESH: "1", NEXT_PUBLIC_MY_DAY_FEED: "" });
    expect(html).not.toContain("data-feed-group");
    expect(html).toContain("data-today-empty");
  }, 60_000);

  it("keeps the old header with both flags off", async () => {
    const html = await draw({});
    expect(html).not.toContain("my-day-hero");
    expect(html).not.toContain("data-tile=");
    expect(html).not.toContain('data-feed-group="overdue"');
    expect(html).not.toContain("data-today-empty");
    expect(html).not.toContain("data-design-refresh");
    expect(html).not.toContain("rf-");
    expect(html).toContain("Good morning, Asha");
  }, 60_000);

  it("draws the same page under the whole Aroh design", async () => {
    const mine = await draw({ NEXT_PUBLIC_MY_DAY_REFRESH: "1" });
    const whole = await draw({ NEXT_PUBLIC_DESIGN_REFRESH: "1" });
    expect(whole).toBe(mine);
  }, 60_000);
});
