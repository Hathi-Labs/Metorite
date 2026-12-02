/**
 * STU-REL-R4c-3 fence: a Studio relation to a bare `task`, `person` or `project` searches the owning
 * app by name.
 *
 * Each search goes through the client of the owning app (`projectsApi`, `peopleApi`), the one way
 * to call `/api/projects` and `/api/people`. The test stubs `fetch`, so it reads the real path of
 * each client. A hit never names its record by its id, and a refusal never shows the message of the
 * error.
 *
 * Mutations (each was run, and each turned this file red):
 * M1. `relatedPickFailed` returns the message of a 403: "gives the same fixed words".
 * M2. `searchPeople` keeps the email as the id: "picks the people id".
 * M3. `searchTasks` sends a query of 1 or 2 characters: "sends no short query".
 * M4. `hitNameOf` gives the id for an empty name: the "(untitled)" tests.
 * M5. `treeProjects` keeps a folder: "skips a folder" and "asks GET /projects/tree once".
 * M6. `projectSearch` reads the tree on each key: "asks GET /projects/tree once".
 */
import { readdirSync, readFileSync } from "node:fs";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import { PeopleApiError } from "@/app/people/lib/api";
import { ProjectsApiError } from "@/app/projects/lib/api";

import { UNTITLED } from "./corePick";
import {
  RELATED_PICK_FAILED, RELATED_PICK_PAGE, RELATED_SEARCH_REFUSED, ShortTaskQuery, TASK_QUERY_SHORT,
  projectSearch, relatedPickFailed, relatedPickTarget, relatedPicker, searchPeople, searchTasks, treeProjects,
} from "./relatedPick";
import { PICK_FAILED } from "./relationPick";

const T1 = "11111111-aaaa-4aaa-8aaa-111111111111";
const T2 = "22222222-bbbb-4bbb-8bbb-222222222222";
const T3 = "33333333-cccc-4ccc-8ccc-333333333333";

const calls: string[] = [];
let answer: { status: number; body: unknown } = { status: 200, body: { rows: [] } };

beforeEach(() => {
  calls.length = 0;
  answer = { status: 200, body: { rows: [] } };
  vi.stubGlobal("fetch", vi.fn(async (url: string) => {
    calls.push(url);
    return new Response(JSON.stringify(answer.body), { status: answer.status });
  }));
});

afterEach(() => {
  vi.unstubAllGlobals();
});

const TASK = relatedPickTarget("task")!;
const PERSON = relatedPickTarget("person")!;
const PROJECT = relatedPickTarget("project")!;

describe("the related pick target", () => {
  it("names each bare core name, and nothing else", () => {
    expect(TASK).toEqual({ related: "task", label: "Task" });
    expect(PERSON).toEqual({ related: "person", label: "Person" });
    expect(PROJECT).toEqual({ related: "project", label: "Project" });
    // The same object each time, so the memo of a control keeps its picker.
    expect(relatedPickTarget("task")).toBe(TASK);
    for (const kind of ["crm.company", "site", "toString", "", null]) expect(relatedPickTarget(kind)).toBeNull();
  });
});

describe("the task search", () => {
  it("sends no short query: an empty box and 1 or 2 characters throw the hint and call nothing", async () => {
    for (const q of ["", "  ", "a", "ab", " ab "]) {
      await expect(searchTasks(q)).rejects.toBeInstanceOf(ShortTaskQuery);
    }
    expect(calls).toEqual([]);
    expect(relatedPickFailed(TASK, new ShortTaskQuery())).toBe(TASK_QUERY_SHORT);
    expect(TASK_QUERY_SHORT).toBe("Type 3 or more characters to search tasks.");
  });

  it("asks GET /projects/search with the trimmed words, and a task number at any length", async () => {
    await searchTasks("  pump ");
    await searchTasks("#7");
    expect(calls).toEqual(["/api/projects/search?q=pump", "/api/projects/search?q=%237"]);
  });

  it("names each hit by its title, drops a hit with no id and the ids of the field, and keeps 10", async () => {
    const many = Array.from({ length: 14 }, (_, i) => ({ id: `t${i}`, title: `Task ${i}` }));
    answer.body = { rows: [{ id: T1, title: "Fix the pump" }, { title: "No id" }, { id: T2, title: "Held" }, ...many] };
    const hits = await searchTasks("pump", [T2]);
    expect(hits[0]).toEqual({ id: T1, name: "Fix the pump" });
    expect(hits.map((h) => h.id)).not.toContain(T2);
    expect(hits).toHaveLength(RELATED_PICK_PAGE);
    expect(RELATED_PICK_PAGE).toBe(10);
  });

  it("reads (untitled) for an empty title and for a title that only repeats the id", async () => {
    answer.body = { rows: [{ id: T1, title: "  " }, { id: T2, title: T2.toUpperCase() }, { id: T3, title: null }] };
    const hits = await searchTasks("abc");
    expect(hits).toEqual([{ id: T1, name: UNTITLED }, { id: T2, name: UNTITLED }, { id: T3, name: UNTITLED }]);
  });
});

describe("the person search", () => {
  it("asks the active people of GET /people with the words", async () => {
    await searchPeople(" asha ");
    await searchPeople("");
    expect(calls).toEqual(["/api/people?q=asha&status=active", "/api/people?status=active"]);
  });

  it("picks the people id, never the email or the app user id, and the preferred name first", async () => {
    answer.body = { rows: [
      { id: T1, name: "Asha Rao", preferred_name: "Ash", email: "asha@example.com", user_id: T3 },
      { id: T2, name: "Ravi Kumar", preferred_name: "  ", email: "ravi@example.com" },
    ] };
    const hits = await searchPeople("a");
    expect(hits).toEqual([{ id: T1, name: "Ash" }, { id: T2, name: "Ravi Kumar" }]);
    expect(JSON.stringify(hits)).not.toContain("@example.com");
    expect(JSON.stringify(hits)).not.toContain(T3);
  });

  it("keeps 10 people, drops the ids of the field and a row with no id, and never names one by its id", async () => {
    const many = Array.from({ length: 12 }, (_, i) => ({ id: `p${i}`, name: `Person ${i}` }));
    answer.body = { rows: [{ name: "No id" }, { id: T1, name: "" }, { id: T2, name: "Held" }, ...many] };
    const hits = await searchPeople("", [T2]);
    expect(hits[0]).toEqual({ id: T1, name: UNTITLED });
    expect(hits.map((h) => h.id)).not.toContain(T2);
    expect(hits).toHaveLength(10);
  });
});

describe("the project search", () => {
  const tree = {
    rows: [
      { id: "space", name: "Operations", kind: "project", children: [
        { id: "fold", name: "Pump folder", kind: "folder", children: [{ id: T1, name: "Pump repair", kind: "project" }] },
        { id: T2, name: "Night shift", children: [] },
      ] },
    ],
    personal: [{ id: T3, name: "My pump notes", kind: "project", personal: true, children: [] }],
  };

  it("skips a folder, reads its children, and takes the personal rows too", () => {
    expect(treeProjects(tree as never).map((p) => p.id)).toEqual(["space", T1, T2, T3]);
    expect(treeProjects({})).toEqual([]);
  });

  it("asks GET /projects/tree once for the life of the picker, and filters the names here", async () => {
    answer.body = tree;
    const search = projectSearch();
    expect(await search("PUMP")).toEqual([{ id: T1, name: "Pump repair" }, { id: T3, name: "My pump notes" }]);
    expect(await search("pump", [T1])).toEqual([{ id: T3, name: "My pump notes" }]);
    expect((await search("")).map((h) => h.id)).toEqual(["space", T1, T2, T3]);
    expect(calls).toEqual(["/api/projects/tree"]);
    // A second picker reads the tree again.
    await projectSearch()("x");
    expect(calls).toHaveLength(2);
  });

  it("keeps 10 projects, and reads (untitled) for a project with no name", async () => {
    answer.body = { rows: [{ id: T1, name: "" }, ...Array.from({ length: 12 }, (_, i) => ({ id: `p${i}`, name: `Plant ${i}` }))] };
    const hits = await projectSearch()("");
    expect(hits[0]).toEqual({ id: T1, name: UNTITLED });
    expect(hits).toHaveLength(10);
  });

  it("keeps no failed read, so the next key reads the tree again", async () => {
    answer = { status: 500, body: { detail: "db down" } };
    const search = projectSearch();
    await expect(search("a")).rejects.toBeInstanceOf(ProjectsApiError);
    answer = { status: 200, body: tree };
    expect(await search("night")).toEqual([{ id: T2, name: "Night shift" }]);
    expect(calls).toEqual(["/api/projects/tree", "/api/projects/tree"]);
  });
});

describe("a failed search", () => {
  it("gives the same fixed words for a 403 and a 404, never the message", async () => {
    for (const status of [403, 404]) {
      answer = { status, body: { detail: "projects_access_denied: group ops only" } };
      const task = await searchTasks("pump").catch((e: unknown) => e);
      expect(task).toBeInstanceOf(ProjectsApiError);
      expect(relatedPickFailed(TASK, task)).toBe("You cannot search tasks.");
      const project = await projectSearch()("x").catch((e: unknown) => e);
      expect(relatedPickFailed(PROJECT, project)).toBe("You cannot search projects.");
      const person = await searchPeople("a").catch((e: unknown) => e);
      expect(person).toBeInstanceOf(PeopleApiError);
      expect(relatedPickFailed(PERSON, person)).toBe("You cannot search people.");
    }
    expect(Object.values(RELATED_SEARCH_REFUSED).join(" ")).not.toMatch(/group|denied/);
  });

  it("gives the fixed try-again words for each other failure", () => {
    expect(relatedPickFailed(TASK, new ProjectsApiError("database is down at db.py:12", 500))).toBe(RELATED_PICK_FAILED);
    expect(relatedPickFailed(PERSON, new PeopleApiError("bad gateway", 502))).toBe(RELATED_PICK_FAILED);
    expect(relatedPickFailed(PROJECT, new Error("TypeError: fetch failed"))).toBe(RELATED_PICK_FAILED);
    expect(relatedPickFailed(TASK, "x")).toBe(RELATED_PICK_FAILED);
    expect(RELATED_PICK_FAILED).toBe(PICK_FAILED);
  });

  it("gives each picker its own search and its own words", async () => {
    expect(relatedPicker(TASK).label).toBe("Task");
    expect(relatedPicker(PERSON).failed(new PeopleApiError("x", 403))).toBe("You cannot search people.");
    answer.body = { rows: [{ id: T1, name: "Plant" }] };
    expect(await relatedPicker(PROJECT).search("pl", [])).toEqual([{ id: T1, name: "Plant" }]);
    expect(calls).toEqual(["/api/projects/tree"]);
  });
});

describe("the one client of each app", () => {
  it("lib/studio calls /api/projects and /api/people only through their clients, with no fetch of its own", () => {
    const dir = new URL("./", import.meta.url);
    const files = readdirSync(dir).filter((f) => /\.tsx?$/.test(f) && !/\.test\.tsx?$/.test(f));
    expect(files).toContain("relatedPick.ts");
    for (const f of files) {
      const src = readFileSync(new URL(f, dir), "utf8");
      expect(src, f).not.toMatch(/fetch\s*\(\s*[`"'][^`"']*\/api\/(projects|people)/);
    }
    const related = readFileSync(new URL("relatedPick.ts", dir), "utf8");
    expect(related).toContain('from "@/app/projects/lib/api"');
    expect(related).toContain('from "@/app/people/lib/api"');
    expect(related).not.toMatch(/\bfetch\s*\(/);
  });
});
