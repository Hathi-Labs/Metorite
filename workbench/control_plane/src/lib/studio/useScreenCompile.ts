"use client";

/**
 * The compile line of the strip under the app (STU-CF-R2). It compiles each draft screen with the
 * ONE compiler of the page (`screenCompiler`), the same one that `CustomScreen` uses, so a screen
 * that draws and its line here come from one compile and one cache. It sends nothing to a server.
 */
import { useEffect, useState } from "react";

import { useStudioCodeFirstOn, useStudioMapsOn } from "@/lib/shell/shellPrefs";

import { NO_COMPILE, type CompileState, type IdeScreen } from "./ideShell";
import type { ScreenCompiler } from "./screenCompile";

const OFF: CompileState = Object.freeze({ phase: "off", ms: null, errors: Object.freeze([]) });
const COMPILING: CompileState = Object.freeze({ phase: "compiling", ms: null, errors: Object.freeze([]) });

/**
 * The line of the strip for `screens`: one compile of each screen with the facts of the frame, so the line and the
 * Stage come from one compile and one cache entry (STU-MAPS MAPS-1a review P1). `maps` is the `studio_maps` fact, with
 * the code-first fact, as `CustomScreen` passes it. Pure over the compiler, so a test runs it.
 */
export async function compileStrip(
  screens: readonly IdeScreen[],
  compiler: Pick<ScreenCompiler, "compile">,
  runtimeVersion: string,
  codeFirst: boolean,
  maps: boolean,
): Promise<CompileState> {
  const errors = new Set<string>();
  let ms = 0;
  for (const s of screens) {
    const from = performance.now();
    const r = await compiler.compile(s.files, runtimeVersion, s.entry, codeFirst, maps);
    ms += performance.now() - from;
    if (r.ok) continue;
    const lines = r.error.problems?.map((p) => `${p.file}:${p.line}:${p.column} ${p.text}`) ?? [];
    for (const l of lines.length ? lines : [`${s.path} ${r.error.message}`]) errors.add(l);
  }
  return { phase: errors.size ? "failed" : "ok", ms, errors: [...errors] };
}

export function useScreenCompile(screens: readonly IdeScreen[], enabled: boolean): CompileState {
  const [done, setDone] = useState<{ screens: readonly IdeScreen[]; state: CompileState } | null>(null);
  // STU-LAND (task 5554): the strip compiles with the rule of the frame, so a curated library is no strip error in a
  // code-first org, and main's rule holds in each other org.
  const codeFirst = useStudioCodeFirstOn();
  // STU-MAPS MAPS-1a: the map imports, with the code-first fact only, as the frame of `CustomScreen` compiles them.
  const mapsFact = useStudioMapsOn();
  const maps = codeFirst && mapsFact;

  useEffect(() => {
    if (!enabled || screens.length === 0) return;
    let alive = true;
    const set = (state: CompileState) => { if (alive) setDone({ screens, state }); };
    void (async () => {
      try {
        const mod = await import("@/lib/studio/screenCompile");
        const runtime = await mod.loadScreenRuntime();
        set(await compileStrip(screens, mod.screenCompiler(), runtime.version, codeFirst, maps));
      } catch (err) {
        set({ phase: "failed", ms: null, errors: [err instanceof Error ? err.message : "The compiler did not start."] });
      }
    })();
    return () => { alive = false; };
  }, [screens, enabled, codeFirst, maps]);

  if (screens.length === 0) return NO_COMPILE;
  if (!enabled) return OFF;
  return done && done.screens === screens ? done.state : COMPILING;
}
