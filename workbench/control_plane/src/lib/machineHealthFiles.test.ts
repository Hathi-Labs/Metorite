// The public `/machine-health/<name>` (MCAP-5a, task 5122). Fences:
//
// 1. No drift: for each of the five names the served text equals the repo file
//    byte for byte. Mutation: edit a repo file and serve an old copy, or edit
//    the text in the build.
// 2. Only the allow-list is served. Mutation: build a path from the name.
// 3. The route lists exactly the allow-list and answers 404 for any other name.
import { readFileSync } from "node:fs";
import { join } from "node:path";
import { describe, expect, it } from "vitest";

import * as route from "@/app/machine-health/[name]/route";

import { machineHealthResponse, machineHealthText } from "./machineHealthFiles";
import { MACHINE_HEALTH_FILES, MACHINE_HEALTH_NAMES } from "./machineHealthNames";

const ROOT = join(process.cwd(), "..", "..");
const REPO: Record<string, string> = {
  "machine_health_report.py": "scripts/machine_health_report.py",
  "metorite-machine-health.service": "scripts/machine_health/metorite-machine-health.service",
  "metorite-machine-health.timer": "scripts/machine_health/metorite-machine-health.timer",
  "com.metorite.machine-health.plist": "scripts/machine_health/com.metorite.machine-health.plist",
  "metorite-machine-health.xml": "scripts/machine_health/metorite-machine-health.xml",
};

describe("the machine health files are the repo files", () => {
  it("names five files", () => {
    expect([...MACHINE_HEALTH_NAMES].sort()).toEqual(Object.keys(REPO).sort());
  });

  it.each(Object.keys(REPO))("serves %s byte for byte", async (name) => {
    const repo = readFileSync(join(ROOT, REPO[name]));
    const res = await route.GET(new Request(`http://x/machine-health/${name}`), { params: Promise.resolve({ name }) });
    expect(res.status).toBe(200);
    expect(Buffer.from(await res.arrayBuffer()).equals(repo)).toBe(true);
    expect(res.headers.get("content-type")).toBe(MACHINE_HEALTH_FILES[name as keyof typeof MACHINE_HEALTH_FILES].type);
    expect(res.headers.get("x-content-type-options")).toBe("nosniff");
  });

  it("lists the allow-list as the static params, and no dynamic params", () => {
    expect(route.generateStaticParams().map((p) => p.name)).toEqual([...MACHINE_HEALTH_NAMES]);
    expect(route.dynamicParams).toBe(false);
    expect(route.dynamic).toBe("force-static");
  });

  it.each(["../box_connect.sh", "box_connect.sh", "..%2Fbox_connect.sh", "", "machine_health_report.py/", "__proto__", "constructor"])(
    "reads nothing for the name %j",
    (name) => {
      expect(machineHealthText(name)).toBeNull();
      expect(machineHealthResponse(name).status).toBe(404);
    },
  );
});
