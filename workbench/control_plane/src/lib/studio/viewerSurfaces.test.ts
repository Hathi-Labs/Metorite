/**
 * J2a fix round 2: no owner surface draws for a viewer.
 *
 * Since J2a, `GET /api/studio/packages/{id}` answers a viewer too: a member who reads an app
 * that another member owns, through an install. The answer says `access: viewer` and holds the
 * INSTALLED version, not the draft. Each other package route stays the owner's, so a viewer gets
 * 404 there. This file holds the readers of that one route.
 *
 * 1. The IDE (`getPackageDraft`, and `fetchDraft` of the draft watch) refuses a viewer with the
 *    "not on" state, as before J2a. So `/studio/build?pkg=` shows "This app is not available to
 *    you", and draws no editor, no Save, no Publish and no Draft badge.
 * 2. The app page (`getPackage`) keeps `access`, and draws only the reads (`page.test.ts`).
 * 3. A scan: each workbench reader of the route itself reads `packageAccess`, and each other
 *    caller of a package path names an owner route. A new reader fails here until it decides.
 *
 * Mutation 1: drop the `packageAccess` check of `getPackageDraft`. "the IDE refuses a viewer"
 * turns red. Mutation 2: read the route in a new file with no `packageAccess`. "each reader of
 * the route reads packageAccess" turns red.
 */
import { readdirSync, readFileSync, statSync } from "node:fs";
import { join, relative } from "node:path";
import { fileURLToPath } from "node:url";
import { describe, expect, it } from "vitest";

import { fetchDraft } from "./draftWatch";
import { getPackageDraft } from "./packageDraft";
import { STUDIO_OFF, getPackage } from "./realDoor";

const ID = "123e4567-e89b-12d3-a456-426614174000";
const reply = (body: unknown) =>
  (async () => new Response(JSON.stringify(body), { status: 200 })) as unknown as typeof fetch;
const VIEWER = { package: { id: ID, name: "Visits", access: "viewer", version: 1, manifest: { id: "v" } }, objects: [] };
const OWNER = { package: { id: ID, name: "Visits", live_version: 2, manifest: { id: "v" } }, objects: [] };

describe("the IDE refuses a viewer, as before J2a", () => {
  it("getPackageDraft says off for a viewer and for an access that it does not know", async () => {
    await expect(getPackageDraft(ID, reply(VIEWER))).rejects.toThrow(STUDIO_OFF);
    for (const access of ["editor", "", null]) {
      await expect(getPackageDraft(ID, reply({ ...OWNER, package: { ...OWNER.package, access } })))
        .rejects.toThrow(STUDIO_OFF);
    }
    await expect(getPackageDraft(ID, reply(OWNER))).resolves.toMatchObject({ id: ID, liveVersion: 2 });
  });
  it("the draft watch of the IDE stops on a viewer, as on a 404", async () => {
    await expect(fetchDraft(ID, reply(VIEWER))).rejects.toThrow(STUDIO_OFF);
  });
  it("the app page keeps the access, so it draws the reads only", async () => {
    expect((await getPackage(ID, reply(VIEWER))).access).toBe("viewer");
    expect((await getPackage(ID, reply(OWNER))).access).toBe("owner");
  });
});

/** `src/` of the workbench. */
const SRC = fileURLToPath(new URL("../..", import.meta.url));

function sources(dir: string): string[] {
  const out: string[] = [];
  for (const name of readdirSync(dir)) {
    const path = join(dir, name);
    if (statSync(path).isDirectory()) out.push(...sources(path));
    else if (/\.tsx?$/.test(name) && !/\.test\.tsx?$/.test(name)) out.push(path);
  }
  return out;
}

/** Each call of a path under `/api/studio/packages/<id>`, by file. */
function packagePaths(): Map<string, string[]> {
  const found = new Map<string, string[]>();
  for (const file of sources(SRC)) {
    const text = readFileSync(file, "utf8");
    for (const m of text.matchAll(/`\/api\/studio\/packages\/\$\{[^}]+\}([^`]*)`/g)) {
      const rel = relative(SRC, file).replace(/\\/g, "/");
      found.set(rel, [...(found.get(rel) ?? []), m[1]]);
    }
  }
  return found;
}

/**
 * The owner routes: a viewer gets 404 on each, so they draw nothing for a viewer. `lifetime`, `keep`
 * and `restore` (PKG-10e) belong to the owner of the private install. A viewer gets `install: null`
 * or 404, so the end-date bar draws nothing for a viewer. `connections` (WS-STU I8a) reads the
 * connections of the owner's draft. A viewer gets 404, so the IDE draws no Connect line for a viewer.
 * `install/consent` and `install` (J6b-2) need `_require_owned` and `studio:publish`. `InstallConsent`
 * draws only under `controls.owner`, so a viewer sees no consent screen. `files` (G8c) holds the draft
 * files. Only the owner reads them (G8a): each other caller gets the one 404, and the Files branch is
 * part of the IDE, which a viewer never opens. `files/check` (G16c-1) keeps the compile result of a
 * draft screen. The PUT and the GET read the draft through `_checked_draft` of
 * `routes/studio/packages.py`: the owner only, and each other caller gets the one 404 of
 * `get_draft_files`. The screen preview sends it only for a files read with `writable: true`, which a
 * viewer never gets, because a viewer reads no file (G16c-2). `layout-report` (LOOK-4c-1) keeps the
 * layout report of the draft: the owner only. The preview page sends it only with the draft hash
 * that `getPackage` keeps for an owner answer (LOOK-4c-2).
 */
// SHARE-1g-2: `install/roles` and `audience` name people. The server answers the owner only, and the button sits in the
// owner bar (`AppAccessDialog.test.tsx`).
// SHARE-3a-2a: `share`, `share/check` and the removal (`share/<user id>`) name people too. The server answers the owner with
// `studio:publish` only. The ask for an approval (`versions/<n>/approval`) is the owner's as well.
// `revisions` (G17, ONE-1c): the history of a draft is owner-only.
// STU-ART-4: `assets/{name}` with no query makes, uploads and deletes a graphic. The route is the owner's only.
// STU-FILE Q2 (task 5774): the upload of a file (`objects/<name>/files?field=`) refuses a viewer with 403 `read_only`.
// `backups` (STU-MCP S3c and S3d): `_owned` of `routes/studio/backups.py` gives each caller but the owner the one 404.
const OWNER_ROUTES = /^\/(assets\/\$\{[^}]+\}$|backups\$\{rest\}$|backups\/\$\{[^}]+\}\/\$\{rest\}$|backups\/\$\{[^}]+\}(\/restore)?$|objects\/\$\{[^}]+\}\/files\?field=|draft\?|files$|files\/check$|layout-report$|tree(\/check)?$|backups$|logo$|versions|versions\/\$\{[^}]+\}(\/approval)?|delete-preview|lifetime|keep|restore|revisions|connections|install\/consent\?|install$|install\/roles(\?scope=|$)|audience(\?after=|$)|share$|share\/check$|share\/\$\{[^}]+\}$)/;

/**
 * The routes that a viewer reaches on purpose. `views` (AF-10a) answers each member who reaches the
 * app. A viewer reads their own private views and every shared view, with each hidden part dropped,
 * and the server refuses a viewer a share (403 `read_only`). The strip (STU-AF-10b-2) shows Share
 * only to the owner of the package.
 * The file of a record (D13b, `routes/studio/files.py`) answers a viewer too, but only at the live
 * version, and only a file whose row holds that version (D13c round 2). The recordPdf block (D13d)
 * gives a viewer its "Open PDF" link to that route.
 * The run_as consent (STU-B6c-2) answers the member that another person named, and that member is
 * often a viewer of the app. `install/run-as/consent` carries no owner gate on purpose (STU-B6c-3).
 * `screen` (L1b D4) answers only the screen files of the APPROVED installed version that the caller
 * sees, behind `STUDIO_CODE_SCREENS_ORGS`. `screenFiles.ts` reads it only for a viewer answer, and
 * reads the owner route `files` for the owner.
 * STU-FILE Q6 (task 5775): `fileRef.ts` builds the serve path of that file for `door.file` and `door.download` of a
 * screen, after each part passed its grammar. It is the one module that builds it for the real door.
 */
const VIEWER_ROUTES = /^\/(install\/run-as\/consent$|views(\?object=|\/\$\{[^}]+\}$|$)|objects\/\$\{[^}]+\}\/records\/\$\{[^}]+\}\/files\/\$\{[^}]+\}$|screen$|logo\?size=\$\{[^}]+\}&v=\$\{[^}]+\}$|assets\/\$\{[^}]+\}\?view=\$\{[^}]+\}$)/;

/** STU-RUN-2 (task 6019): the route itself, as the app runs: the published version, for the owner too. */
const LIVE = "?live=1";

describe("each workbench caller of a package path", () => {
  it("each reader of the route reads packageAccess", () => {
    const readers = [...packagePaths()].filter(([, tails]) => tails.includes("") || tails.includes(LIVE)).map(([f]) => f).sort();
    // packageDelete.ts sends the DELETE of the route, an owner route (404 for a viewer).
    expect(readers).toEqual(["lib/studio/packageDelete.ts", "lib/studio/packageDraft.ts", "lib/studio/realDoor.ts"]);
    for (const file of ["lib/studio/packageDraft.ts", "lib/studio/realDoor.ts"]) {
      expect(readFileSync(join(SRC, file), "utf8"), file).toContain("packageAccess(");
    }
    const del = readFileSync(join(SRC, "lib/studio/packageDelete.ts"), "utf8");
    const at = del.indexOf("`/api/studio/packages/${encodeURIComponent(id)}`");
    expect(del.slice(at, at + 120)).toContain('method: "DELETE"');
  });
  it("each other package path is an owner route", () => {
    for (const [file, tails] of packagePaths()) {
      for (const tail of tails.filter((t) => t !== "" && t !== LIVE && !VIEWER_ROUTES.test(t))) expect(tail, file).toMatch(OWNER_ROUTES);
    }
  });
  it("only the views door, the file link of the recordPdf block, the run_as consent, the screen read, the logo picture and an app graphic send a route that a viewer reaches", () => {
    const users = [...packagePaths()].filter(([, tails]) => tails.some((t) => VIEWER_ROUTES.test(t))).map(([f]) => f);
    expect(users.sort()).toEqual(["lib/studio/fileRef.ts", "lib/studio/installConsent.ts", "lib/studio/logoApi.ts", "lib/studio/realDoor.ts", "lib/studio/recordPdfModel.ts", "lib/studio/savedViewsDoor.ts", "lib/studio/screenFiles.ts"]);
  });
  it("only the app page mounts the app delete, behind the owner guard", () => {
    const users = sources(SRC).filter((f) => readFileSync(f, "utf8").includes("<DeletePackageButton"))
      .map((f) => relative(SRC, f).replace(/\\/g, "/"));
    // STU-AF1: the app frame (behind NEXT_PUBLIC_STUDIO_APP_FRAME) mounts it too, behind the same owner guard.
    expect(users.sort()).toEqual(["app/studio/package-preview/AppFrame.tsx", "app/studio/package-preview/page.tsx"]);
    // Task 5280: the library card (the member's own list) and the IDE (the owner's draft) share the hook.
    const hooked = sources(SRC).filter((f) => readFileSync(f, "utf8").includes("usePackageDelete("))
      .map((f) => relative(SRC, f).replace(/\\/g, "/"));
    expect(hooked.sort()).toEqual(["app/studio/build/page.tsx", "app/studio/components/AppsGallery.tsx",
      "components/studio/DeletePackageButton.tsx", "components/studio/usePackageDelete.tsx"]);
    const frame = readFileSync(join(SRC, "app/studio/package-preview/AppFrame.tsx"), "utf8");
    expect(frame.slice(frame.indexOf("controls.owner ? ("), frame.indexOf("<DeletePackageButton"))).not.toContain(": ");
  });
});
