"use client";

/**
 * What the assistant can do (INT-SHAPE, `integrations_console.md` §3.12).
 *
 * D99: a member talks to ONE assistant. WS-67: it loads the tools of a request
 * by itself. So this page names no internal agent, no tool id and no token
 * count, and it holds no switch. It replaces "Built-in skills" and its table
 * of agents. The areas are written here by hand: the family texts of the
 * gateway are words for a model. Fence: `assistantView.test.tsx`.
 */

import Link from "next/link";

import Icon from "@/components/Icon";
import { productName } from "@/lib/brand";

export const ASSISTANT_AREAS: { icon: string; title: string; line: string }[] = [
  { icon: "FolderKanban", title: "Projects and tasks", line: "Find, create and update tasks, plan a project, and report on it." },
  { icon: "Mail", title: "Email", line: "Find and summarise mail, draft and send replies, and set up your email rules." },
  { icon: "CalendarDays", title: "Your day", line: "Plan the day, block time, and move what you did not finish." },
  { icon: "Users", title: "Customers", line: "Look up leads, deals and contacts, move a deal, and log what happened." },
  { icon: "FileText", title: "Documents", line: "Make a report or a slide deck, with charts, from your company's data." },
  { icon: "Globe", title: "The web", line: "Look something up on the web and read a page." },
  { icon: "History", title: "Memory", line: "Remember what you tell it, and recall an earlier conversation." },
  { icon: "Hammer", title: "Apps and workflows", line: "Build an app in Studio, and run a workflow that your company published." },
];

/** `canOpenConnected`: the member holds the `integrations` feature. Else the link would bounce. */
export default function AssistantView({ canOpenConnected = true }: { canOpenConnected?: boolean }) {
  return (
    <div className="@container min-h-0 flex-1 overflow-y-auto">
      <div className="flex flex-col gap-4 p-4">
        <p className="max-w-2xl text-sm text-muted-foreground">
          {productName()} has one assistant. Ask for what you need, and it picks the right tools by itself. It sees only
          what you can open.
        </p>
        <ul className="grid grid-cols-1 gap-3 @xl:grid-cols-2 @4xl:grid-cols-3 @7xl:grid-cols-4">
          {ASSISTANT_AREAS.map((a) => (
            <li key={a.title} className="flex items-start gap-3 rounded-lg border border-border bg-card p-4">
              <Icon name={a.icon} className="mt-0.5 h-4 w-4 shrink-0 text-muted-foreground" />
              <div className="min-w-0">
                <h2 className="text-sm font-medium text-foreground">{a.title}</h2>
                <p className="mt-1 text-xs text-muted-foreground">{a.line}</p>
              </div>
            </li>
          ))}
        </ul>
        <p className="text-sm text-muted-foreground">
          It also uses the tools that your company{" "}
          {canOpenConnected ? (
            <Link href="/integrations?view=connections" className="text-primary hover:underline">connected</Link>
          ) : (
            "connected"
          )}, and the{" "}
          <Link href="/studio?kind=skills" className="text-primary hover:underline">skills that you made</Link> in Studio.
        </p>
      </div>
    </div>
  );
}
