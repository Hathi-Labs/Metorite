"use client";

/**
 * The compile line of the strip under the app (STU-CF-R2). It compiles each draft screen with the
 * ONE compiler of the page (`screenCompiler`), the same one that `CustomScreen` uses, so a screen
 * that draws and its line here come from one compile and one cache. It sends nothing to a server.
 */
import { useEffect, useState } from "react";

import { useStudioCodeFirstOn } from "@/lib/shell/shellPrefs";

import { NO_COMPILE, type CompileState, type IdeScreen } from "./ideShell";

const OFF: CompileState = Object.freeze({ phase: "off", ms: null, errors: Object.freeze([]) });
const COMPILING: CompileState = Object.freeze({ phase: "compiling", ms: null, errors: Object.freeze([]) });

export function useScreenCompile(screens: readonly IdeScreen[], enabled: boolean): CompileState {
  const [done, setDone] = useState<{ screens: readonly IdeScreen[]; state: CompileState } | null>(null);
  // STU-LAND (task 5554): the strip compiles with the rule of the frame, so a curated library is no strip error in a
  // code-first org, and main's rule holds in each other org.
  const codeFirst = useStudioCodeFirstOn();

  useEffect(() => {
    if (!enabled || screens.length === 0) return;
    let alive = true;
    const set = (state: CompileState) => { if (alive) setDone({ screens, state }); };
    void (async () => {
      try {
        const mod = await import("@/lib/studio/screenCompile");
        const runtime = await mod.loadScreenRuntime();
        const errors = new Set<string>();
        let ms = 0;
        for (const s of screens) {
          const from = performance.now();
          const r = await mod.screenCompiler().compile(s.files, runtime.version, s.entry, codeFirst);
          ms += performance.now() - from;
          if (r.ok) continue;
          const lines = r.error.problems?.map((p) => `${p.file}:${p.line}:${p.column} ${p.text}`) ?? [];
          for (const l of lines.length ? lines : [`${s.path} ${r.error.message}`]) errors.add(l);
        }
        set({ phase: errors.size ? "failed" : "ok", ms, errors: [...errors] });
      } catch (err) {
        set({ phase: "failed", ms: null, errors: [err instanceof Error ? err.message : "The compiler did not start."] });
      }
    })();
    return () => { alive = false; };
  }, [screens, enabled, codeFirst]);

  if (screens.length === 0) return NO_COMPILE;
  if (!enabled) return OFF;
  return done && done.screens === screens ? done.state : COMPILING;
}
