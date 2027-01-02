/**
 * The one line of a folded write receipt (`foldedSummary` of
 * `ProjectToolCards.tsx`, task 7536). A done write opens folded, so this line
 * is all that the member reads: it names each task, and it shows no «marks»,
 * no id and no second line.
 *
 * A card folds after the browser measured it, so this test catches the
 * `summary` that the receipt gives to its `RollupCard`.
 */
import { createElement } from "react";
import { renderToStaticMarkup } from "react-dom/server";
import { beforeEach, describe, expect, it, vi } from "vitest";

const cards = vi.hoisted(() => [] as { summary?: string; receipt?: boolean }[]);

vi.mock("next/navigation", () => ({ useRouter: () => ({ push: vi.fn() }) }));
vi.mock("@/components/RollupCard", async (load) => ({
  ...(await load<typeof import("@/components/RollupCard")>()),
  default: (p: { summary?: string; receipt?: boolean }) => {
    cards.push(p);
    return null;
  },
}));

import ProjectToolCards from "./ProjectToolCards";

const PARENT = "3f2504e0-4f89-41d3-9a0c-0305e82c3301";
const A = "0f8fad5b-d9cb-469f-a165-70867728950e";
const B = "7c9e6679-7425-40de-944b-e07fc1f90ae7";

/** The folded line of one done call. */
function line(name: string, result: string): string | undefined {
  renderToStaticMarkup(
    createElement(ProjectToolCards, { toolEvents: [{ id: "t-1", name, status: "done", result } as never] }),
  );
  expect(cards).toHaveLength(1);
  expect(cards[0].receipt).toBe(true);
  return cards[0].summary;
}

describe("the folded line of a write receipt", () => {
  beforeEach(() => {
    cards.length = 0;
  });

  // The form of `writes.py` `add_subtasks`.
  // Mutations: draw the detail for a receipt with task rows, or drop the title.
  it("names each task by its number and its title", () => {
    expect(line(
      "add_subtasks",
      `Added to «To Do» under #9 «Open the shop»:\n  full_id: ${PARENT}\n`
        + `- #12 «Fix the gate» · status «To Do» · todo\n  full_id: ${A}\n`
        + `- #15 «Paint the wall» · status «To Do» · todo\n  full_id: ${B}`,
    )).toBe("#12 Fix the gate · #15 Paint the wall");
  });

  // The form of `milestones.py` `_receipt`. Its second line is for Mira.
  // Mutations: drop `unfenced`, or drop the cut at the first line.
  it("shows the first line of a receipt with no task row, without marks", () => {
    expect(line(
      "propose_plan",
      "Done. «First sale» has 2 tasks.\n"
        + "Say this in one or two short sentences, with a link named Open the plan.\n"
        + `  link: /projects?project=${PARENT}&view=plan\n  plan_id: ${A}\n  milestone_id: ${B}`,
    )).toBe("Done. First sale has 2 tasks.");
  });
});
