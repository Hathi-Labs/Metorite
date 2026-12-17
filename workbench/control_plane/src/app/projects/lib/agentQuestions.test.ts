/**
 * Projects · Questions for me — the rules of the list (WS-55 EA-18b,
 * `external_agent_access.md` §12.8).
 *
 * Mutations caught, by test:
 * - the "Everyone" tab shows without the server's count (tab test);
 * - the badge reads the "everyone" count and not "mine" (badge test);
 * - a typed archive request routes to `/activities` (route test);
 * - the browser derives `kind` from the option ids (kind test);
 * - a row with a hidden parent shows a made-up name (group test);
 * - the query names an organization or an address (query test);
 * - the old order of the rows changes inside a group (group test).
 */
import { describe, expect, it } from "vitest";

import { answerPayload } from "./agentRuns";
import {
  QUESTIONS_COPY,
  type QuestionRow,
  ageText,
  answerRoute,
  agentName,
  askedLine,
  badgeCount,
  cappedLine,
  durationText,
  emptyCopy,
  everyoneTabShown,
  groupByProject,
  keepRowsAfterFailedRead,
  queryKey,
  rowsAreStale,
  pathLabel,
  questionActivity,
  questionsCount,
  questionsPage,
  questionsQuery,
  readOnlyLine,
  ADDRESSEE_GONE_TEXT,
  addresseeGoneLine,
  goneAddressee,
  goneOfRow,
  runLine,
  tabLabel,
  asksLine,
  whyTag,
} from "./agentQuestions";
import { ASK_AGAIN_TEXT, agentPillText, goneReport, runIsGone } from "./agentRuns";

const NOW = Date.parse("2026-11-11T12:00:00Z");

function wire(over: Record<string, unknown> = {}) {
  return {
    run_id: "r1",
    activity_id: "a1",
    task_id: "t1",
    task_number: 7,
    task_title: "Pick a database",
    agent_name: "Claude Code",
    client_via: "mcp:claude-code",
    asked_at: "2026-11-11T09:00:00Z",
    run_started_at: "2026-11-11T08:30:00Z",
    project_path: [
      { id: "p1", name: "Metorite" },
      { id: "p2", name: "AI Studio" },
    ],
    question: {
      kind: "question",
      body: "Which database?",
      options: [
        { id: "pg", label: "Postgres", recommended: true },
        { id: "my", label: "MySQL" },
      ],
      allow_multiple: false,
    },
    can_answer: true,
    why: "created",
    ...over,
  };
}

describe("the wire", () => {
  it("reads a full page", () => {
    const page = questionsPage({
      rows: [wire()],
      counts: { mine: 3, everyone: 8 },
      total: 3,
      offset: 0,
      limit: 100,
      capped: true,
    });
    expect(page.rows).toHaveLength(1);
    expect(page.counts).toEqual({ mine: 3, everyone: 8 });
    expect(page.capped).toBe(true);
    expect(page.rows[0].why).toBe("created");
    expect(page.rows[0].question.options.map((o) => o.id)).toEqual(["pg", "my"]);
  });

  it("reads a shape it cannot read as an empty page", () => {
    for (const bad of [null, undefined, "x", 3, {}, { rows: "no" }]) {
      const page = questionsPage(bad);
      expect(page.rows).toEqual([]);
      expect(page.counts).toEqual({ mine: 0, everyone: null });
      expect(page.capped).toBe(false);
    }
  });

  it("drops a row with no run, no question or no activity", () => {
    const page = questionsPage({
      rows: [wire(), { run_id: "x" }, { ...wire(), question: null }, { ...wire(), activity_id: 3 }],
    });
    expect(page.rows).toHaveLength(1);
  });

  it("keeps the server's kind and never reads it off the options", () => {
    // M: a browser that derives `kind` from option ids calls this a request.
    const row = questionsPage({
      rows: [
        wire({
          question: {
            kind: "question",
            body: "x",
            options: [{ id: "approve", label: "Approve" }, { id: "decline", label: "Decline" }],
            allow_multiple: false,
          },
        }),
      ],
    }).rows[0];
    expect(row.question.kind).toBe("question");
    expect(answerRoute(row)).toBe("activities");
  });

  it("reads an unknown kind and an unknown why as the safe values", () => {
    const row = questionsPage({
      rows: [wire({ why: "boss", question: { kind: "weird", body: null, options: null } })],
    }).rows[0];
    expect(row.why).toBeNull();
    expect(row.question.kind).toBe("question");
    expect(row.question.options).toEqual([]);
    expect(row.can_answer).toBe(true);
  });

  it("keeps the asked_you reason, and an older gateway still says To you (AP-16)", () => {
    const row = questionsPage({ rows: [wire({ why: "asked_you" })] }).rows[0];
    expect(row.why).toBe("asked_you");
    expect(row.addressee).toBeNull();
    expect(asksLine(row)).toBe("To you");
    expect(asksLine({ why: "created" })).toBeNull();
    expect(asksLine({ why: null })).toBeNull();
  });

  it("treats a missing can_answer as false", () => {
    const raw = wire();
    delete (raw as Record<string, unknown>).can_answer;
    expect(questionsPage({ rows: [raw] }).rows[0].can_answer).toBe(false);
  });
});

describe("the route of an answer", () => {
  it("sends a typed archive request to archive-approval", () => {
    const row = questionsPage({
      rows: [wire({ question: { kind: "archive_request", body: "Archive?", options: [], allow_multiple: false } })],
    }).rows[0];
    expect(answerRoute(row)).toBe("archive-approval");
  });

  it("sends any other question to the activities route", () => {
    expect(answerRoute(questionsPage({ rows: [wire()] }).rows[0])).toBe("activities");
  });
});

describe("tabs and counts", () => {
  it("words the tabs with their counts", () => {
    expect(tabLabel("mine", 3)).toBe("For me · 3");
    expect(tabLabel("everyone", 8)).toBe("Everyone · 8");
    expect(tabLabel("mine", undefined)).toBe("For me");
  });

  it("shows the Everyone tab only when the server sent its count", () => {
    expect(everyoneTabShown({ mine: 1, everyone: null })).toBe(false);
    expect(everyoneTabShown({ mine: 1, everyone: 0 })).toBe(true);
    expect(everyoneTabShown(null)).toBe(false);
  });

  it("feeds the badge from the mine count and hides zero", () => {
    expect(badgeCount({ counts: { mine: 4, everyone: 9 } })).toBe(4);
    expect(badgeCount({ counts: { mine: 0, everyone: 9 } })).toBeUndefined();
    expect(badgeCount(null)).toBeUndefined();
  });

  it("says the capped note under either sort", () => {
    const page = { capped: true, rows: new Array(200).fill(null) as QuestionRow[] };
    expect(cappedLine(page, "oldest")).toBe("Showing the oldest 200");
    expect(cappedLine(page, "newest")).toBe("Showing the newest 200");
    expect(cappedLine({ ...page, capped: false }, "oldest")).toBeNull();
  });

  it("holds the two empty states", () => {
    expect(emptyCopy("mine")).toEqual({
      message: "No question waits on you.",
      hint: "When an agent asks, it shows here.",
    });
    expect(emptyCopy("everyone").message).toBe("No agent waits on anyone.");
  });
});

describe("the query", () => {
  it("names the scope, the sort and the limit, and the project when one is picked", () => {
    expect(questionsQuery({})).toBe("scope=mine&sort=oldest&limit=200");
    expect(questionsQuery({ scope: "everyone", project: "p9", sort: "newest", limit: 0 })).toBe(
      "scope=everyone&project=p9&sort=newest&limit=0",
    );
  });

  it("never names an organization or a person (R5)", () => {
    const q = questionsQuery({ scope: "mine", project: "p1" });
    expect(q).not.toMatch(/org|tenant|email|member|me=/i);
  });
});

describe("the row words", () => {
  it("tags why the reader sees a row", () => {
    expect(whyTag("asked_you")).toBe("The agent asked you");
    expect(whyTag("created")).toBe("You created this task");
    expect(whyTag("assigned")).toBe("Assigned to you");
    expect(whyTag("my_agent")).toBe("Your agent asked");
    expect(whyTag(null)).toBeNull();
  });

  it("SW-121e: a stand-in reads the reason and the name of the addressee", () => {
    const row = questionsPage({
      rows: [wire({ why: "stand_in", addressee: { name: "Asha", is_you: false } })],
    }).rows[0];
    expect(row.why).toBe("stand_in");
    expect(whyTag(row.why, row.addressee)).toBe("You answer for Asha");
    expect(whyTag("stand_in", { name: null, is_you: false })).toBe("You answer for a member");
    expect(whyTag("stand_in")).toBe("You answer for a member");
    // The other reasons do not read the addressee.
    expect(whyTag("asked_you", row.addressee)).toBe("The agent asked you");
  });

  it("words the ages", () => {
    expect(ageText("2026-11-11T09:00:00Z", NOW)).toBe("3 h");
    expect(ageText("2026-11-11T11:48:00Z", NOW)).toBe("12 m");
    expect(ageText("2026-11-11T11:59:50Z", NOW)).toBe("just now");
    expect(ageText("2026-11-08T12:00:00Z", NOW)).toBe("3 d");
    expect(ageText(null, NOW)).toBeNull();
    expect(durationText("2026-11-11T09:19:00Z", NOW)).toBe("2 h 41 m");
    expect(durationText("2026-11-11T11:59:50Z", NOW)).toBe("under a minute");
  });

  it("words the two lines of a row", () => {
    const row = questionsPage({ rows: [wire()] }).rows[0];
    expect(askedLine(row, NOW)).toBe("Claude Code asked 3 h ago");
    expect(runLine(row, NOW)).toBe("Run started 3 h ago · waiting 3 h 0 m");
    expect(askedLine({ agent_name: null, asked_at: null }, NOW)).toBe("An agent asked");
  });

  it("words the read-only line and the counts", () => {
    expect(readOnlyLine("Priya")).toBe(
      "Only Priya, the creator of the task, its assignees, or an owner, admin or manager can answer this",
    );
    expect(questionsCount(1)).toBe("1 question");
    expect(questionsCount(2)).toBe("2 questions");
    expect(QUESTIONS_COPY.allProjects).toBe("All projects");
  });
});

describe("the gone addressee (SW-121e2)", () => {
  it("pins the card text", () => {
    expect(ADDRESSEE_GONE_TEXT).toBe("{name} can no longer open this task. The agent must ask again.");
    expect(addresseeGoneLine("Lena")).toBe(
      "Lena can no longer open this task. The agent must ask again.",
    );
    expect(addresseeGoneLine("")).toBe(
      "The person that the agent asked can no longer open this task. The agent must ask again.",
    );
  });

  it("reads the server's key, and the newest take wins over for", () => {
    const question = { id: "q1", content: { body: "Merge?", for: "lena@x.test" } };
    const open = { id: "q1", addressee_gone: true };
    expect(goneAddressee(open, question)).toBe("lena@x.test");
    expect(goneAddressee({ id: "q1", addressee_gone: false }, question)).toBeNull();
    expect(goneAddressee({ id: "q1" }, question)).toBeNull();
    expect(goneAddressee({ id: "q0", addressee_gone: true }, question)).toBeNull();
    expect(goneAddressee(null, question)).toBeNull();
    const taken = [
      { type: "addressed" as const, seq: 5, content: { for: "old@x.test", question: "q1" } },
      { type: "addressed" as const, seq: 8, content: { for: "sam@x.test", question: "q1" } },
      { type: "addressed" as const, seq: 9, content: { for: "other@x.test", question: "q9" } },
    ];
    expect(goneAddressee(open, { id: "q1", content: {} }, taken)).toBe("sam@x.test");
    // The highest seq wins, not the last row of the array.
    const shuffled = [taken[1], taken[2], taken[0]];
    expect(goneAddressee(open, { id: "q1", content: {} }, shuffled)).toBe("sam@x.test");
  });
});

describe("the gone question of the Questions list (SW-121e3)", () => {
  const base = {
    run_id: "r1", activity_id: "a1", task_id: "t1", task_title: "T", question: { body: "Q?" },
    can_answer: true, why: "asked_you", addressee: { name: "Lena Berg", is_you: false },
  };

  it("keeps the server's key on the row, and reads no rule", () => {
    const [gone, kept, older] = questionsPage({
      rows: [{ ...base, addressee_gone: true }, { ...base, addressee_gone: false }, base],
    }).rows;
    expect(goneOfRow(gone)).toBe("Lena");
    expect(goneOfRow(kept)).toBeNull();
    // An older gateway, and a flag-off org, send no key: the row is as before.
    expect(goneOfRow(older)).toBeNull();
    expect("addressee_gone" in older).toBe(false);
  });

  it("names nobody when the row names nobody", () => {
    expect(goneOfRow({ addressee_gone: true, addressee: null })).toBe("");
    expect(goneOfRow({ addressee_gone: true })).toBe("");
  });

  it("the tag asks for no answer on a gone question, with the neutral word", () => {
    expect(ASK_AGAIN_TEXT).toBe("Ask again");
    for (const why of ["asked_you", "stand_in", "my_agent", null] as const) {
      expect(whyTag(why, { name: "Lena", is_you: false }, true)).toBe("Ask again");
    }
    expect(whyTag("asked_you", null, false)).toBe("The agent asked you");
    expect(whyTag(null, null, false)).toBeNull();
  });

  it("runIsGone: one run, one task, the server's key, an open run", () => {
    const gone = {
      task_id: "t1", status: "awaiting" as const,
      open_elicitation: { addressee_gone: true },
    } as Parameters<typeof runIsGone>[0];
    expect(runIsGone(gone, "t1")).toBe(true);
    // Another task id does not read it.
    expect(runIsGone(gone, "t2")).toBe(false);
    // The run ended, or was answered: no open question, no key.
    expect(runIsGone({ ...gone!, status: "completed" } as never, "t1")).toBe(false);
    expect(runIsGone({ ...gone!, open_elicitation: null } as never, "t1")).toBe(false);
    // A live question after a gone one.
    expect(runIsGone({ ...gone!, open_elicitation: { addressee_gone: false } } as never, "t1")).toBe(false);
    // The flag off: no key. No run at all.
    expect(runIsGone({ ...gone!, open_elicitation: {} } as never, "t1")).toBe(false);
    expect(runIsGone(null, "t1")).toBe(false);
    expect(runIsGone(undefined, "t1")).toBe(false);
  });

  it("goneReport: reports true, and its cleanup reports false, with the newest callback", () => {
    const calls: [string, string, boolean][] = [];
    let current: ((id: string, gone: boolean) => void) | undefined = (id, g) => calls.push(["a", id, g]);
    // Not gone: nothing reports, and there is no cleanup.
    expect(goneReport(() => current, "t1", false)).toBeUndefined();
    expect(calls).toEqual([]);
    // Gone: reports (id, true) at once.
    const cleanup = goneReport(() => current, "t1", true);
    expect(calls).toEqual([["a", "t1", true]]);
    // A new callback with the same facts: no effect runs, so nothing reports.
    current = (id, g) => calls.push(["b", id, g]);
    expect(calls).toHaveLength(1);
    // The run is answered, ends, or the panel unmounts: the cleanup reports
    // false to the newest callback, for the id of the effect.
    cleanup?.();
    expect(calls).toEqual([["a", "t1", true], ["b", "t1", false]]);
    // A task switch: the old effect cleans up with the OLD id, the new one reports its own.
    const next = goneReport(() => current, "t2", true);
    expect(calls.at(-1)).toEqual(["b", "t2", true]);
    next?.();
    expect(calls.at(-1)).toEqual(["b", "t2", false]);
    // No callback: no error.
    current = undefined;
    expect(() => goneReport(() => current, "t3", true)?.()).not.toThrow();
  });

  it("the pill reads neither Needs you nor Waiting for", () => {
    const facts = { memberEmail: "ravi@x.test", viewerEmail: "ravi@x.test" };
    expect(agentPillText("awaiting", { ...facts, gone: true }).text).toBe("Ask again");
    expect(agentPillText("awaiting", { ...facts, gone: false }).text).toBe("Needs you");
    expect(agentPillText("awaiting", { memberEmail: "ravi@x.test", gone: true }).text).toBe("Ask again");
    expect(agentPillText("awaiting", { memberEmail: "ravi@x.test" }).text).toBe("Waiting for Ravi");
    // Another state is not touched by the key.
    expect(agentPillText("working", { gone: true }).text).not.toBe("Ask again");
  });
});

describe("the groups", () => {
  it("groups rows under their project path, in the server's order", () => {
    const rows = questionsPage({
      rows: [
        wire({ activity_id: "a1" }),
        wire({ activity_id: "a2", run_id: "r2", project_path: [{ id: "p1", name: "Metorite" }] }),
        wire({ activity_id: "a3", run_id: "r3" }),
      ],
    }).rows;
    const groups = groupByProject(rows);
    expect(groups.map((g) => g.key)).toEqual(["p1/p2", "p1"]);
    expect(groups[0].rows.map((r) => r.activity_id)).toEqual(["a1", "a3"]);
    expect(pathLabel(groups[0].path)).toBe("Metorite › AI Studio");
  });

  it("gathers rows with an empty path in one group", () => {
    const rows = questionsPage({
      rows: [wire({ project_path: [] }), wire({ activity_id: "a2", run_id: "r2", project_path: [] })],
    }).rows;
    const groups = groupByProject(rows);
    expect(groups).toHaveLength(1);
    expect(pathLabel(groups[0].path)).toBe("");
  });
});

describe("the shared answer", () => {
  it("builds the elicitation the card reads, with the options in the agent's order", () => {
    const row = questionsPage({ rows: [wire()] }).rows[0];
    const act = questionActivity(row);
    expect(act.id).toBe("a1");
    expect(act.type).toBe("elicitation");
    expect(act.signal_metadata?.options?.map((o) => o.id)).toEqual(["pg", "my"]);
    expect(act.signal_metadata?.allow_multiple).toBe(false);
  });

  it("answers by option id through the one payload of the run panel", () => {
    const row = questionsPage({
      rows: [wire({ question: { kind: "question", body: "x", allow_multiple: true, options: [
        { id: "pg", label: "Postgres" }, { id: "my", label: "MySQL" },
      ] } })],
    }).rows[0];
    const body = answerPayload(
      questionActivity(row),
      { Question: { selected: ["Postgres", "MySQL"], freeform: " also SQLite " } },
      "key-1",
    );
    expect(body).toEqual({
      type: "prompt",
      idempotency_key: "key-1",
      selected: ["pg", "my"],
      body: "also SQLite",
    });
  });
});

describe("the expiry of a typed request", () => {
  const req = (expires_at?: string) =>
    questionsPage({
      rows: [wire({ question: { kind: "archive_request", body: "x", options: [], allow_multiple: false, expires_at } })],
    }).rows[0];

  it("reaches the card as the stamp the run panel reads", () => {
    const act = questionActivity(req("2999-01-01T00:00:00Z"));
    expect(act.content_metadata?.request).toEqual({ kind: "archive_task", expires_at: "2999-01-01T00:00:00Z" });
  });

  it("a request with no stamp reads as expired, as the gateway reads it", () => {
    expect(questionActivity(req()).content_metadata?.request?.expires_at).toBeNull();
  });

  it("a free question carries no request", () => {
    expect(questionActivity(questionsPage({ rows: [wire()] }).rows[0]).content_metadata).toBeUndefined();
  });
});

describe("rows of an old query", () => {
  const mine = queryKey({ scope: "mine", project: "", sort: "oldest" });
  const everyone = queryKey({ scope: "everyone", project: "", sort: "oldest" });

  it("keys differ per scope, project and sort", () => {
    expect(mine).not.toBe(everyone);
    expect(queryKey({ scope: "mine", project: "p1", sort: "oldest" })).not.toBe(mine);
    expect(queryKey({ scope: "mine", project: "", sort: "newest" })).not.toBe(mine);
  });

  it("rows are stale only when read for another query", () => {
    expect(rowsAreStale(null, mine)).toBe(false);
    expect(rowsAreStale(mine, mine)).toBe(false);
    expect(rowsAreStale(mine, everyone)).toBe(true);
  });

  it("a failed read clears rows of another query and keeps rows of the same one", () => {
    expect(keepRowsAfterFailedRead(mine, everyone)).toBe(false);
    expect(keepRowsAfterFailedRead(mine, mine)).toBe(true);
  });
});


describe("agentName (task 4071)", () => {
  it("names the lane on its client when the run has a label", () => {
    expect(agentName({ agent_name: "Box metorite-home", agent_label: "lane-devx" })).toBe(
      "lane-devx on Box metorite-home",
    );
  });
  it("falls back to the client, then to the label alone", () => {
    expect(agentName({ agent_name: "Claude Code", agent_label: null })).toBe("Claude Code");
    expect(agentName({ agent_name: "Claude Code" })).toBe("Claude Code");
    expect(agentName({ agent_name: "Claude Code", agent_label: "   " })).toBe("Claude Code");
    expect(agentName({ agent_name: null, agent_label: "lane-devx" })).toBe("lane-devx");
    expect(agentName({ agent_name: null, agent_label: null })).toBeNull();
  });
  it("the asked line uses the lane", () => {
    expect(askedLine({ agent_name: "Box metorite-home", agent_label: "lane-merge", asked_at: null }, NOW)).toBe(
      "lane-merge on Box metorite-home asked",
    );
  });
});

describe("the asker and the addressee (task 3911)", () => {
  // A question asked of member A by a run of member B, read by member C in
  // "Everyone". C is neither, so both lines name a person.
  const everyone = wire({
    agent_label: "lane-x",
    why: null,
    run_member: { name: "Bina", is_you: false },
    addressee: { name: "Asha", is_you: false },
  });

  it("names the label, the client and the member B in the head line", () => {
    const row = questionsPage({ rows: [everyone] }).rows[0];
    expect(askedLine(row, NOW)).toBe("lane-x on Claude Code asked 3 h ago · for Bina");
  });

  it("names the member A in the To line", () => {
    const row = questionsPage({ rows: [everyone] }).rows[0];
    expect(asksLine(row)).toBe("To Asha");
  });

  it("says you when the reader is the member or the addressee", () => {
    const row = questionsPage({
      rows: [
        wire({
          why: "asked_you",
          run_member: { name: "Bina", is_you: true },
          addressee: { name: "Asha", is_you: true },
        }),
      ],
    }).rows[0];
    expect(askedLine(row, NOW)).toBe("Claude Code asked 3 h ago · for you");
    expect(asksLine(row)).toBe("To you");
  });

  it("says a member when the directory holds no name", () => {
    const row = questionsPage({
      rows: [wire({ run_member: { name: null, is_you: false }, addressee: { name: "  ", is_you: false } })],
    }).rows[0];
    expect(askedLine(row, NOW)).toBe("Claude Code asked 3 h ago · for a member");
    expect(asksLine(row)).toBe("To a member");
  });

  it("keeps the old lines for an older gateway", () => {
    const row = questionsPage({ rows: [wire({ addressee: null })] }).rows[0];
    expect(row.run_member).toBeNull();
    expect(askedLine(row, NOW)).toBe("Claude Code asked 3 h ago");
    expect(asksLine(row)).toBeNull();
  });

  it("says To the task's people for a question with no for", () => {
    const row = questionsPage({
      rows: [wire({ why: null, run_member: { name: "Bina", is_you: false }, addressee: null })],
    }).rows[0];
    expect(asksLine(row)).toBe("To the task's people");
  });

  it("sends a typed archive request to the run's member", () => {
    const row = questionsPage({
      rows: [
        wire({
          why: "my_agent",
          run_member: { name: "Bina", is_you: true },
          addressee: null,
          question: { kind: "archive_request", body: "Archive it?", options: [], allow_multiple: false },
        }),
      ],
    }).rows[0];
    expect(asksLine(row)).toBe("To you");
  });
});
