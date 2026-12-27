"use client";

/**
 * The four shared states of a Studio layout (STU-LY-1): loading, empty, error, no permission,
 * and the filtered-empty that differs from the true empty.
 *
 * Spec: `project-docs/specs/studio_layouts.md` §3. One component for every layout preset. It
 * composes `EmptyState` (the empty box, with its disabled arm) and `Skeleton` (the loading shape),
 * so it adds no colour, no control and no second empty state. Which state to draw, and each
 * sentence, come from `lib/studio/blockState.ts`. A preset never writes its own copy of them.
 *
 * **A wrapper too (task 6603).** A screen of a Studio app may wrap a whole view in it, the way
 * Suspense works: `<StudioBlockState loading={loading} error={error} onRetry={load}>…</StudioBlockState>`.
 * Then it draws the skeleton while the view loads, the error with Retry when the read fails, and
 * its children otherwise. Round 5 of the Studio build eval found both Mira apps written so, and
 * every view drew "No undefined yet." in place of its content. A block that counts its rows
 * (`rows` given) keeps the old rule: no rows draws the empty state. The props go through
 * `kitProps`, so a name that the block does not read logs one error, and the render check fails.
 * Fence: `StudioBlockState.test.ts`.
 */

import { Children, type ReactNode, useRef } from "react";

import { EmptyState } from "@/components/EmptyState";
import { Skeleton, SkeletonBoard, SkeletonRows } from "@/components/ui/Skeleton";
import {
  blockLoadingLabel,
  blockStateCopy,
  blockStateKind,
  type BlockStateInput,
  type BlockStateWords,
} from "@/lib/studio/blockState";
import { kitProps, type PartSpec } from "@/lib/studio/kit/kitProps";

/** The shape of the block that loads, so nothing moves when the rows land. */
export type BlockShape = "rows" | "board" | "stats" | "tile";

export interface StudioBlockStateProps extends Partial<BlockStateInput>, BlockStateWords {
  shape?: BlockShape;
  onCreate?: () => void;
  onClearFilters?: () => void;
  onRetry?: () => void;
  /** The content that the block wraps. It draws when the block is not loading, failed or empty. */
  children?: ReactNode;
}

/** The count of `rows`: a number, or the length of a row list (the shadcn name). Undefined when not given. */
function rowCount(rows: unknown): number | undefined {
  if (typeof rows === "number") return rows;
  if (Array.isArray(rows)) return rows.length;
  return undefined;
}

const BLOCK_STATE: PartSpec = {
  known: [
    "loading", "error", "forbidden", "retryable", "signedOut", "missing", "rows", "filtersActive",
    "noun", "create", "askWho", "refusedHint", "errorWords", "period", "allClear",
    "shape", "onCreate", "onClearFilters", "onRetry",
  ],
  aliases: { isLoading: "loading", count: "rows", filtered: "filtersActive", onReload: "onRetry", retry: "onRetry" },
  hint: "StudioBlockState takes loading, error, rows (a count), noun, create, onRetry and onCreate, or wraps a view as its children.",
};

/** Draws the state of a block. With rows, it draws its children (or nothing). As a wrapper with no
 * `rows`, it draws its children unless the block loads, failed or may not be read. */
export default function StudioBlockState(raw: StudioBlockStateProps) {
  const props = kitProps("StudioBlockState", raw, BLOCK_STATE);
  const { shape = "rows", onCreate, onClearFilters, onRetry, children } = props;
  // A wrapper that drew its children once keeps them through a reload (review of PR 4848). A screen
  // that sets loading again after each write would else lose the sort, search and page of a table.
  const drewChildren = useRef(false);
  const counted = rowCount(props.rows);
  const input: BlockStateInput = {
    loading: Boolean(props.loading),
    error: props.error ? String(props.error) : null,
    forbidden: Boolean(props.forbidden),
    retryable: props.retryable,
    signedOut: props.signedOut,
    missing: props.missing,
    rows: counted ?? 0,
    filtersActive: Boolean(props.filtersActive),
  };
  const kind = blockStateKind(input);
  // A wrapper: no rows given, and children that draw something. Children that draw nothing (an empty
  // list, false) keep the empty state, because a page is never blank (blockState.ts rule 1).
  const wraps = counted === undefined && Children.toArray(children).length > 0;
  const showChildren = kind === null
    || (wraps && (kind === "empty" || kind === "filtered"))
    || (wraps && kind === "loading" && drewChildren.current);
  if (showChildren) {
    if (wraps) drewChildren.current = true;
    return <>{children ?? null}</>;
  }

  if (kind === "loading") {
    const label = blockLoadingLabel(props.noun);
    if (shape === "board") return <SkeletonBoard columns={3} label={label} />;
    // One tile of a dashboard (STU-LY-7): the block is a single card, so the skeleton is one card.
    if (shape === "tile") {
      return (
        <div role="status" aria-busy="true" aria-label={label}>
          <Skeleton className="h-24 w-full" />
        </div>
      );
    }
    if (shape === "stats") {
      return (
        <div className="grid grid-cols-2 gap-3 p-3 sm:grid-cols-4" role="status" aria-busy="true" aria-label={label}>
          {Array.from({ length: 4 }, (_, i) => <Skeleton key={i} className="h-20 w-full" />)}
        </div>
      );
    }
    return <SkeletonRows count={6} className="p-3" label={label} />;
  }

  const copy = blockStateCopy(kind, { ...props, retryable: input.retryable, signedOut: input.signedOut });
  const run = kind === "empty" ? onCreate : kind === "filtered" ? onClearFilters : kind === "error" ? onRetry : undefined;
  return (
    <div role={kind === "error" ? "alert" : "status"} className="flex flex-1 flex-col">
      <EmptyState
        icon={copy.icon}
        message={copy.message}
        tone={props.allClear && kind === "empty" ? "success" : "muted"}
        hint={copy.hint}
        action={copy.action && run ? { label: copy.action, onClick: run } : undefined}
      />
    </div>
  );
}
