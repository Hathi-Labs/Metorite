/**
 * A screen that draws EVERY export of `@cc/ui/blocks` in the real locked frame (STU-CF-R1, task 5554).
 * `e2e/studio-kit-every-export.spec.ts` mounts it. Each case sits in its own boundary, so one crash names
 * its export and does not blank the rest. The cases are the table of `renderCases.tsx`, the same one that
 * the vitest fence `renderEveryExport.test.tsx` draws to markup.
 */
import { Component } from "react";
import type { ReactNode } from "react";

import * as blocks from "@cc/ui/blocks";

import { KIT_RENDER_CASES, KIT_SHAPE_CASES } from "./renderCases";

class Case extends Component<{ name: string; children: ReactNode }, { error: string | null }> {
  state = { error: null as string | null };
  static getDerivedStateFromError(e: unknown) {
    return { error: e instanceof Error ? e.message : String(e) };
  }
  render() {
    if (this.state.error !== null) return <p data-case-error={this.props.name}>{this.props.name}: {this.state.error}</p>;
    return this.props.children;
  }
}

export default function EveryExport() {
  return (
    <div data-exports={Object.keys(blocks).sort().join(",")} className="flex flex-col gap-4 p-4">
      {Object.keys(KIT_RENDER_CASES).map((name) => (
        <section key={name} data-case={name} className="rounded-lg border border-border p-3">
          <h2 className="mb-2 text-xs text-muted-foreground">{name}</h2>
          <Case name={name}>{KIT_RENDER_CASES[name]()}</Case>
        </section>
      ))}
      {Object.keys(KIT_SHAPE_CASES).map((name) => (
        <section key={name} data-shape={name} className="rounded-lg border border-border p-3">
          <h2 className="mb-2 text-xs text-muted-foreground">{name}</h2>
          <Case name={name}>{KIT_SHAPE_CASES[name]()}</Case>
        </section>
      ))}
    </div>
  );
}
