"use client";

/**
 * The detail of a Studio step on the working trail: the code that a save
 * wrote, and the terminal of a check (owner, 2026-12-07: "more insight into
 * what code is being written or what scripts are run, like Claude Code").
 *
 * It draws what `studioSteps.ts` read from the step. It is read-only: a code
 * block with line numbers, cut at {@link CODE_CAP} lines with a "Show all"
 * toggle. It holds no editor. It uses the trail's own terminal surface, so a
 * check looks like a script run (`RunDetail`).
 *
 * Fence: `StudioStepDetail.test.tsx`.
 */

import { useState } from "react";

import AppIcon from "@/components/Icon";
import Button from "@/components/ui/Button";
import type { ToolStep } from "@/lib/toolSteps";
import type { StudioFileChange } from "@/lib/studio/studioSteps";

/** The most lines of one code block before "Show all". */
export const CODE_CAP = 80;

interface Line {
  sign: "+" | "-" | " ";
  text: string;
}

/** The lines of a change: a write shows the new code, a patch shows the lines out and in. */
export function codeLines(f: StudioFileChange): Line[] {
  if (f.op === "write") return f.code.map((text) => ({ sign: " ", text }));
  if (f.op === "patch") {
    return [
      ...f.find.map((text): Line => ({ sign: "-", text })),
      ...f.replace.map((text): Line => ({ sign: "+", text })),
    ];
  }
  return [];
}

function CodeBlock({ file }: { file: StudioFileChange }) {
  const [all, setAll] = useState(false);
  const lines = codeLines(file);
  const shown = all ? lines : lines.slice(0, CODE_CAP);
  const counts = file.added !== null || file.removed !== null
    ? `+${file.added ?? 0}${file.removed !== null ? ` −${file.removed}` : ""}`
    : "";
  return (
    <div data-studio-file={file.path} className="rounded-md bg-term-bg border border-term-fg/10 overflow-hidden min-w-0">
      <div className="flex items-center gap-1.5 px-2.5 py-1 border-b border-term-fg/10 font-mono text-[10px] text-term-muted">
        <AppIcon name="FileText" size={10} />
        <span className="truncate min-w-0 text-term-fg">{file.path}</span>
        <span className="ml-auto shrink-0 tabular-nums">{file.op === "delete" ? "deleted" : counts}</span>
      </div>
      {lines.length > 0 && (
        <div data-studio-code="" className="max-h-80 overflow-auto px-2.5 py-1.5 font-mono text-[11px] leading-snug">
          {shown.map((l, i) => (
            <div
              key={i}
              className={`flex gap-2 min-w-0 ${l.sign === "+" ? "bg-success/15" : l.sign === "-" ? "bg-destructive/15" : ""}`}
            >
              {/* A patch has no file line numbers, and a count from 1 would lie. */}
              {file.op === "write" && (
                <span aria-hidden className="w-7 shrink-0 select-none text-right tabular-nums text-term-muted">{i + 1}</span>
              )}
              <span
                data-line-sign={l.sign}
                className="min-w-0 whitespace-pre-wrap break-all text-term-fg"
              >
                {l.sign === " " ? "" : `${l.sign} `}{l.text}
              </span>
            </div>
          ))}
        </div>
      )}
      {lines.length > CODE_CAP && (
        <div className="px-2.5 pb-1.5">
          <Button
            variant="text"
            size="none"
            layout=""
            aria-expanded={all}
            onClick={() => setAll((v) => !v)}
            className="text-[10px] text-term-muted underline-offset-2 hover:underline"
          >
            {all ? "Show fewer lines" : `Show all ${lines.length} lines`}
          </Button>
        </div>
      )}
    </div>
  );
}

/** The terminal of a check: `$ check`, then its lines, or "running". */
function CheckTerminal({ step }: { step: ToolStep }) {
  const check = step.check;
  if (!check) return null;
  const running = step.status === "running";
  return (
    <div data-studio-check={check.state} className="rounded-md bg-term-bg border border-term-fg/10 overflow-hidden">
      <div className="px-2.5 pt-1.5 pb-2.5 font-mono text-[11px] leading-relaxed">
        <div className="flex items-baseline gap-2 mb-1">
          <span className="text-term-prompt shrink-0 select-none font-medium">$</span>
          <span className="text-term-fg">check</span>
        </div>
        {running && <div className="text-term-running motion-safe:animate-pulse">checking the screens…</div>}
        {!running && check.lines.map((l, i) => (
          <div
            key={i}
            data-check-line={check.state}
            className={`whitespace-pre-wrap break-words ${check.state === "errors" ? "text-destructive" : "text-term-output"}`}
          >
            {l}
          </div>
        ))}
      </div>
    </div>
  );
}

/**
 * The detail of a Studio step, or null when it has none to show (a step with
 * words only). It never draws an argument or a result as written.
 */
export function StudioStepDetail({ step }: { step: ToolStep }) {
  if (step.check) return <CheckTerminal step={step} />;
  if (step.files && step.files.length > 0) {
    return (
      <div className="space-y-1.5 min-w-0">
        {step.files.map((f, i) => <CodeBlock key={`${f.path}:${i}`} file={f} />)}
      </div>
    );
  }
  return null;
}
