// The repository dialog and the filter controls, drawn (SF-7a, task 4380). The
// runner has no DOM, so each part renders to a string. The decisions are
// fenced in `../lib/githubRepo.test.ts`.
import { readFileSync } from "node:fs";
import { join } from "node:path";
import { createElement } from "react";
import { renderToStaticMarkup } from "react-dom/server";
import { describe, expect, it } from "vitest";

import type { RepoDialogView } from "../lib/githubRepo";
import { EMPTY_FILTERS } from "../lib/grouping";
import { FilterSheetBody } from "./FilterSheet";
import { RepoDialogBody } from "./GitHubRepoDialog";

const noop = () => undefined;
const CONNECT = "CONNECT-CARD";

const draw = (view: RepoDialogView, picked = "", error: string | null = null) =>
  renderToStaticMarkup(
    createElement(RepoDialogBody, {
      view,
      picked,
      busy: false,
      error,
      onPick: noop,
      onLink: noop,
      onUnlink: noop,
      onRetry: noop,
      onClose: noop,
      connect: createElement("p", null, CONNECT),
    }),
  );

const PICKER: RepoDialogView = {
  kind: "picker",
  choices: [
    { value: "1", label: "acme/r1", disabled: false },
    { value: "2", label: "acme/r2", hint: "Linked to a project", disabled: true },
  ],
};

describe("the dialog", () => {
  it("draws the Connect GitHub card with no installation, and no picker", () => {
    const html = draw({ kind: "connect" });
    expect(html).toContain(CONNECT);
    expect(html).not.toContain('aria-haspopup="listbox"');
    expect(html).not.toMatch(/sign[ -]?in/i);
  });

  it("draws the picker, locked until a repository is picked", () => {
    const html = draw(PICKER);
    expect(html).toContain("Link repository");
    expect(html).toMatch(/<button[^>]* disabled=""[^>]*>(?:(?!<\/button>).)*Link repository/);
    expect(html).toContain('aria-haspopup="listbox"');
    expect(html).toContain("Pick a repository");
    expect(html).toContain("read the issue text");
    expect(draw(PICKER, "1")).toContain("acme/r1");
    expect(draw(PICKER, "1")).not.toMatch(
      /<button[^>]* disabled=""[^>]*>(?:(?!<\/button>).)*Link repository/,
    );
  });

  it("shows the sentence of a refused link", () => {
    const html = draw(PICKER, "1", "That repository or that project has a link already. Unlink it first.");
    expect(html).toContain('role="alert"');
    expect(html).toContain("has a link already");
  });

  it("shows a member the link and no write", () => {
    const html = draw({ kind: "linked", fullName: "acme/api", issuesOn: true, canUnlink: false });
    expect(html).toContain("acme/api");
    expect(html).not.toContain("Unlink repository");
    expect(html).not.toContain('aria-haspopup="listbox"');
    expect(html).not.toContain("Integrations");
  });

  it("lets an admin unlink", () => {
    const html = draw({ kind: "linked", fullName: "acme/api", issuesOn: false, canUnlink: true });
    expect(html).toContain("Unlink repository");
    expect(html).toContain('href="/integrations?view=keys&amp;service=github"');
  });

  it("offers a retry for a failed read", () => {
    expect(draw({ kind: "error", text: "Could not read." })).toContain("Try again");
  });

  it("reuses the Connect GitHub card, with no token field and no disconnect", () => {
    const src = readFileSync(join(__dirname, "GitHubRepoDialog.tsx"), "utf-8");
    expect(src).toContain("<GitHubAppConnect connectOnly />");
    expect(src).not.toContain("/api/integrations/github/app/start");
    const card = readFileSync(
      join(__dirname, "../../../components/GitHubAppConnect.tsx"),
      "utf-8",
    );
    expect(card).toContain("canManage && !connectOnly");
    expect(card).toContain("view.canDisconnect && !connectOnly");
  });
});

describe("the Issues control of the filter sheet", () => {
  const sheet = (props: { fromIssues?: boolean; onFromIssues?: () => void }) =>
    renderToStaticMarkup(
      createElement(FilterSheetBody, {
        filters: EMPTY_FILTERS,
        onFilters: noop,
        me: "a@x.test",
        people: [],
        tags: [],
        resultCount: 0,
        activeCount: 0,
        onClearAll: noop,
        ...props,
      } as unknown as Parameters<typeof FilterSheetBody>[0]),
    );

  it("is absent with no link, and pressed when on", () => {
    expect(sheet({})).not.toContain("data-issues-filter");
    expect(sheet({ onFromIssues: noop })).toMatch(/aria-pressed="false"[^>]*data-issues-filter/);
    expect(sheet({ onFromIssues: noop, fromIssues: true })).toMatch(
      /aria-pressed="true"[^>]*data-issues-filter/,
    );
  });
});
