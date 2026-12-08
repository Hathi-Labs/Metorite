/**
 * STORE-2 (task 5573), by render. The "Build an app" entry with the store
 * flag off and on, the rights, the three paths, and the parts of each path.
 * The vitest setup has no DOM, so each case draws the real component to
 * static markup, as `appStoreRender.test.ts` does.
 */
import { createElement } from "react";
import { readFileSync } from "node:fs";
import { renderToStaticMarkup } from "react-dom/server";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import { NO_ACCESS } from "@/lib/access";
import { NAV_SECTIONS, visibleSections } from "@/lib/nav";

const h = vi.hoisted(() => ({ features: ["projects"] as string[] }));

vi.mock("next/link", () => ({
  default: ({ href, children, ...rest }: { href: string; children?: unknown }) =>
    createElement("a", { href, ...rest }, children as never),
}));
vi.mock("next-auth/react", () => ({ useSession: () => ({ data: null, status: "unauthenticated" }) }));
vi.mock("next/navigation", () => ({ useRouter: () => ({ push: () => {} }), useSearchParams: () => new URLSearchParams() }));
vi.mock("@/components/ui/Modal", () => ({
  default: (props: { children?: unknown; title?: string; open?: boolean }) =>
    props.open === false ? null : createElement("div", { "data-modal": "", "data-title": props.title }, props.children as never),
}));
vi.mock("@/components/ui/Toast", () => ({ useToast: () => ({ show: () => {} }) }));
vi.mock("@/components/AccessProvider", () => ({
  useAccess: () => ({
    access: {
      ...NO_ACCESS, authenticated: true, email: "member@example.test", features: h.features, is_admin: false,
      organization: { id: "org-1", slug: "acme-works", display_name: "Acme Works" },
    },
    loading: false,
    stale: false,
    refresh: async () => {},
  }),
}));
vi.mock("@/lib/useCachedResource", () => ({
  useCachedResource: () => ({ data: undefined, loading: true, refreshing: false, error: null, refresh: () => {} }),
}));
vi.mock("@/lib/shell/packageManifest", async (orig) => {
  const real = await orig<typeof import("@/lib/shell/packageManifest")>();
  return { ...real, usePackageManifest: () => real.EMPTY_MANIFEST };
});

import AppLauncher from "@/lib/shell/AppLauncher";
import { claudeCodeCommand } from "@/app/integrations/lib/agents";
import BuildAppButton from "./BuildAppButton";
import BuildAppDialog, { AgentPath, CheckResult, ChoosePath, UploadPath } from "./BuildAppDialog";
import { CHECK_WORDS, STORE_FILE_RULE, UPLOAD_WORDS } from "./folderUpload";
import { BUILD_WORDS, FOLDER_TOOLS, buildBarHref, buildPaths } from "./buildAppEntry";
import { OUTSIDE_KIT_HREF, OUTSIDE_KIT_LABEL } from "./outsideKit/download";

const held = () => visibleSections(NAV_SECTIONS.flatMap((s) => s.items.map((p) => p.feature ?? "")), true);
const launcher = () =>
  renderToStaticMarkup(createElement(AppLauncher, { open: true, onClose: () => {}, sections: held(), pathname: "/" }));
const button = () => renderToStaticMarkup(createElement(BuildAppButton, {}));
const noop = () => {};

beforeEach(() => {
  h.features = ["projects"];
});
afterEach(() => {
  vi.unstubAllEnvs();
});

describe("the entry with the store flag off", () => {
  it("draws nothing: the base has no Build an app", () => {
    h.features = ["studio", "build.apps"];
    expect(button()).toBe("");
    expect(launcher()).not.toContain("data-build-app-button");
    expect(buildPaths(false, ["studio", "build.apps"]).show).toBe(false);
  });
});

describe("the entry with the store flag on", () => {
  beforeEach(() => vi.stubEnv("NEXT_PUBLIC_STUDIO_STORE", "1"));

  it("shows in the store head row for a member with Studio", () => {
    h.features = ["studio", "build.apps"];
    const html = launcher();
    expect(html).toMatch(/data-store-head=""[\s\S]*data-build-app-button=""/);
    expect(html).toContain(`>${BUILD_WORDS.button}<`);
  });

  it("opens no dialog over the store: the store draws the panel in its own dialog", () => {
    const src = readFileSync(new URL("../shell/AppLauncher.tsx", import.meta.url), "utf8");
    expect(src).toMatch(/import\("@\/lib\/studio\/BuildAppDialog"\)\.then\(\(m\) => m\.BuildAppPanel\)/);
    expect(src).toMatch(/<BuildAppButton onOpen=/);
    expect(src.match(/<Modal\b/g)?.length).toBe(2);
  });

  it("shows no entry to a member without Studio, because each path would answer 403", () => {
    h.features = ["projects", "build.apps"];
    expect(button()).toBe("");
    expect(launcher()).not.toContain("data-build-app-button");
  });

  it("the rights of each path", () => {
    expect(buildPaths(true, ["studio", "build.apps"])).toEqual({ show: true, describe: true, agent: true, upload: true });
    // The bar lives in the Apps section of /studio, which needs build.apps.
    expect(buildPaths(true, ["studio"])).toEqual({ show: true, describe: false, agent: true, upload: true });
    expect(buildPaths(true, ["build.apps"]).show).toBe(false);
  });
});

describe("the dialog", () => {
  const all = { show: true, describe: true, agent: true, upload: true };

  it("offers the three paths, each with its action", () => {
    const html = renderToStaticMarkup(createElement(BuildAppDialog, { open: true, onClose: noop, paths: all, onUploadOff: noop }));
    expect(html).toContain(`data-title="${BUILD_WORDS.title}"`);
    for (const id of ["describe", "agent", "upload"]) expect(html).toContain(`data-build-path="${id}"`);
    for (const w of [BUILD_WORDS.describeTitle, BUILD_WORDS.agentTitle, BUILD_WORDS.uploadTitle]) expect(html).toContain(w);
  });

  it("hides a path that the member may not use, or that the server turned off", () => {
    const html = renderToStaticMarkup(createElement(ChoosePath, {
      paths: { ...all, describe: false, upload: false }, onDescribe: noop, onAgent: noop, onUpload: noop,
    }));
    expect(html).not.toContain('data-build-path="describe"');
    expect(html).not.toContain('data-build-path="upload"');
    expect(html).toContain('data-build-path="agent"');
  });

  it("path a goes to the bar of /studio, and has no bar of its own", () => {
    expect(buildBarHref(7)).toBe("/studio?build=7");
    const src = readFileSync(new URL("./BuildAppDialog.tsx", import.meta.url), "utf8");
    expect(src).not.toMatch(/startApp|startBuild|createDraftPackage/);
    const gallery = readFileSync(new URL("../../app/studio/components/AppsGallery.tsx", import.meta.url), "utf8");
    expect(gallery).toMatch(/BUILD_BAR_PARAM/);
    expect(gallery).toMatch(/ref=\{barRef\}/);
  });

  it("path b shows the kit download and the Claude Code setup of Integrations, and names the three tools", () => {
    const html = renderToStaticMarkup(createElement(AgentPath, { onBack: noop }));
    expect(html).toContain(`href="${OUTSIDE_KIT_HREF}"`);
    expect(html).toContain(OUTSIDE_KIT_LABEL);
    expect(html).toContain(claudeCodeCommand("acme-works"));
    for (const tool of FOLDER_TOOLS) expect(html).toContain(tool);
    expect(html).toContain('href="/integrations?view=agents"');
    expect(html.toLowerCase()).not.toMatch(/bearer|api[_ ]key|token=/);
  });

  it("path c has a hidden file input behind a Button, and Save stays off before a check", () => {
    const html = renderToStaticMarkup(createElement(UploadPath, { onBack: noop, onOpen: noop, onOff: noop }));
    expect(html).toMatch(/<input[^>]*type="file"[^>]*class="hidden"/);
    expect(html).toContain(BUILD_WORDS.uploadAction);
    expect(html).toMatch(/<button[^>]*disabled=""[^>]*data-build-save=""|<button[^>]*data-build-save=""[^>]*disabled=""/);
  });

  it("sends each request through folderUpload.ts, and reads the zip only through the one reader", () => {
    const src = readFileSync(new URL("./BuildAppDialog.tsx", import.meta.url), "utf8");
    expect(src).not.toMatch(/\bfetch\(/);
    expect(src).not.toMatch(/fflate/);
    const upload = readFileSync(new URL("./folderUpload.ts", import.meta.url), "utf8");
    expect(upload).toMatch(/from "@\/lib\/zipRead"/);
    expect(upload).not.toMatch(/from "fflate"|import\("fflate"\)/);
    const knowledge = readFileSync(new URL("../../app/knowledge/lib/importExport/zip.ts", import.meta.url), "utf8");
    expect(knowledge).toMatch(/from "@\/lib\/zipRead"/);
    expect(knowledge).not.toMatch(/new Unzip\(|unzipSync\(/);
  });

  // Review F1: README.md beside a good folder. The panel names it, and never says Studio keeps it.
  it("a failed check names the files that cause it, and does not say Studio keeps them", () => {
    const html = renderToStaticMarkup(createElement(CheckResult, { check: {
      ok: false, otherPaths: ["README.md", "notes.txt"], recordActions: { added: [], skipped: [] },
      problems: [{ file: null, line: null, path: "$.files", message: STORE_FILE_RULE }],
    } }));
    expect(html).toContain("data-upload-not-app");
    expect(html).toContain(CHECK_WORDS.notApp);
    expect(html).toContain("<li class=\"break-all\">README.md</li>");
    expect(html).not.toContain(CHECK_WORDS.kept);
    expect(html).not.toContain(STORE_FILE_RULE);
    expect(html).not.toContain("data-upload-other");
  });

  it("a passed check names the files that Studio keeps", () => {
    const html = renderToStaticMarkup(createElement(CheckResult, { check: {
      ok: true, otherPaths: ["lib/util.ts"], recordActions: { added: [], skipped: [] }, problems: [],
    } }));
    expect(html).toContain(CHECK_WORDS.kept);
    expect(html).toContain("lib/util.ts");
  });

  it("the upload step says what to put in the zip", () => {
    const html = renderToStaticMarkup(createElement(UploadPath, { onBack: noop, onOpen: noop, onOff: noop }));
    expect(html).toContain(UPLOAD_WORDS.step);
  });

  // Review F4 and F5: the save goes through afterSave with the unmount guard, and a refusal does not leave
  // the checked state, so the name field and Save stay.
  it("a save answer that comes after Escape or Back opens nothing, and a refused save keeps the name field", () => {
    const src = readFileSync(new URL("./BuildAppDialog.tsx", import.meta.url), "utf8");
    const save = src.slice(src.indexOf("async function save()"), src.indexOf("const folder ="));
    expect(save).toMatch(/afterSave\(made, current\(mine\)\)/);
    expect(save).not.toMatch(/refuse\(/);
    expect(src).toMatch(/alive\.current = false/);
  });
});

