"use client";

/**
 * CSY-9 (task 3409, spec `chat_connected_systems.md` §3.7): the chat part of
 * the side panel of an MCP server, under its switches. An admin sees:
 *
 * - the read-only nudge, only when a tool says destructive and neither switch
 *   is on. A run with no member to approve, such as WhatsApp, refuses that
 *   tool (MCP-NC1). It is words only. The tick stays the admin's act.
 * - what the chat reads: the text of the gateway's `server_brief`.
 * - the chat use in 7 days, and the last chat call. That call has any outcome,
 *   so no word here says that the server answered.
 * - the messages that left the server out, by reason.
 *
 * It draws what its two reads hold and fetches nothing. `ConnectionsView`
 * reads them. A loading part keeps its height with a `Skeleton`.
 */

import { Skeleton } from "@/components/ui/Skeleton";

import type { McpSwitches } from "../lib/connections";
import {
  BRIEF_FAILED,
  BRIEF_HEADING,
  BRIEF_INSTRUCTIONS,
  BRIEF_NO_TOOLS,
  BRIEF_OFF,
  LEFT_OUT_HEADING,
  LEFT_OUT_NONE,
  READ_ONLY_NUDGE,
  USE_FAILED,
  USE_HEADING,
  USE_NONE,
  callsLine,
  lastCallLine,
  leftOutRows,
  readOnlyNudge,
  type McpBrief,
  type McpUse,
  type PanelRead,
} from "../lib/mcpUse";

export interface McpChatSectionProps {
  brief: PanelRead<McpBrief>;
  use: PanelRead<McpUse>;
  /** The pair that the panel draws now. */
  switches: McpSwitches | null;
  /** True when the admin can tick "This key can only read" in this panel. */
  keyEditable: boolean;
  now?: number;
}

/**
 * A tool name with a break point after each `_` and `-`, so a long name wraps
 * at a word join and not inside a word. The same pattern as
 * `breakAtUnderscores` of `AppsGallery.tsx`.
 */
function breakAtJoins(text: string) {
  return text.split(/(?<=[_-])/).map((part, i) => (
    <span key={i}>
      {part}
      {/[_-]$/.test(part) ? <wbr /> : null}
    </span>
  ));
}

function Heading({ children }: { children: string }) {
  return <span className="text-xs text-muted-foreground">{children}</span>;
}

export default function McpChatSection({ brief, use, switches, keyEditable, now }: McpChatSectionProps) {
  const destructive = brief.state === "ready" ? brief.data.destructiveTools : [];
  const nudge = readOnlyNudge(destructive, switches, keyEditable);
  // While the brief loads, a nudge can still come: keep its space, so the
  // brief and the use below it do not move when the read returns (M1).
  const nudgeMayCome = brief.state === "loading" && readOnlyNudge(["?"], switches, keyEditable);
  const usable = use.state === "ready" && use.data.available ? use.data : null;
  const left = usable ? leftOutRows(usable.leftOut7d) : [];
  return (
    <section className="flex flex-col gap-4" data-mcp-chat="">
      {nudgeMayCome ? (
        <div data-read-only-nudge-slot="">
          <Skeleton className="h-16 w-full" />
        </div>
      ) : null}
      {nudge ? (
        <div
          className="flex min-h-16 flex-col gap-1 rounded-lg border border-warning/30 bg-warning/10 px-3 py-2 text-xs text-foreground"
          data-read-only-nudge=""
        >
          <span className="break-words font-medium" data-destructive-tools="">
            Says destructive:{" "}
            {destructive.map((t, i) => (
              <span key={t}>
                {breakAtJoins(t)}
                {i < destructive.length - 1 ? ", " : null}
              </span>
            ))}
          </span>
          <span>{READ_ONLY_NUDGE}</span>
        </div>
      ) : null}

      <div className="flex flex-col gap-1" data-mcp-brief={brief.state}>
        <Heading>{BRIEF_HEADING}</Heading>
        {brief.state === "loading" ? (
          <Skeleton className="h-20 w-full" />
        ) : brief.state === "error" ? (
          <p className="text-sm text-foreground">{BRIEF_FAILED}</p>
        ) : !brief.data.inChat || !brief.data.brief ? (
          <p className="text-sm text-foreground">{BRIEF_OFF}</p>
        ) : (
          <>
            <p className="whitespace-pre-wrap break-words rounded-lg bg-secondary px-3 py-2 text-xs text-foreground">
              {brief.data.brief}
            </p>
            {!brief.data.toolsListed ? <p className="text-xs text-muted-foreground">{BRIEF_NO_TOOLS}</p> : null}
            {!brief.data.instructionsShown ? (
              <p className="text-xs text-muted-foreground">{BRIEF_INSTRUCTIONS}</p>
            ) : null}
          </>
        )}
      </div>

      <div className="flex flex-col gap-1" data-mcp-use={use.state === "ready" && !usable ? "error" : use.state}>
        <Heading>{USE_HEADING}</Heading>
        {use.state === "loading" ? (
          <Skeleton className="h-10 w-full" />
        ) : !usable ? (
          <p className="text-sm text-foreground">{USE_FAILED}</p>
        ) : (
          <>
            <p className="text-sm text-foreground">{usable.calls7d > 0 ? callsLine(usable.calls7d) : USE_NONE}</p>
            {usable.lastCallAt ? (
              <p className="text-xs text-muted-foreground" data-last-chat-call="">
                {lastCallLine(usable.lastCallAt, now)}
              </p>
            ) : null}
          </>
        )}
      </div>

      {use.state === "loading" || usable ? (
        <div className="flex flex-col gap-1" data-mcp-left-out={use.state}>
          <Heading>{LEFT_OUT_HEADING}</Heading>
          {use.state === "loading" ? (
            <Skeleton className="h-5 w-full" />
          ) : left.length === 0 ? (
            <p className="text-sm text-foreground">{LEFT_OUT_NONE}</p>
          ) : (
            <ul className="flex flex-col gap-0.5 text-sm text-foreground">
              {left.map((r) => (
                <li key={r.reason} className="break-words" data-left-out-reason={r.reason}>
                  {r.label}: {r.count}
                </li>
              ))}
            </ul>
          )}
        </div>
      ) : null}
    </section>
  );
}
