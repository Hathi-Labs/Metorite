/**
 * The detail of one tool on `/studio/mcp-tools` (WS-STU B1b-4).
 *
 * The rule of this screen: the member sees ALL of the text that they approve.
 * So the description draws whole, on the page, with no height limit and no
 * scroll box of its own. Approve sits BELOW the text, the hints and the notes,
 * so a member passes all of it before they reach the button. The confirm
 * dialog then holds only the names.
 *
 * ⚠️ The description is untrusted text from another party. It draws as plain
 * text in a `<pre>`, left to right, with isolated bidi. It never goes through
 * HTML or markdown.
 *
 * Fence: `ToolDetail.test.ts`.
 */

import { PageHeader } from "@/components/PageHeader";
import Badge from "@/components/ui/Badge";
import Button from "@/components/ui/Button";
import { clip, descriptionNotes, hintWords, shownDescription, stateWords, type McpTool } from "@/lib/studio/mcpToolsModel";

export function ToolDetail({ tool, mayApprove, onApprove }: {
  tool: McpTool;
  mayApprove: boolean;
  onApprove: () => void;
}) {
  return (
    <section aria-label="The tool to read" className="flex flex-col gap-3 p-3 sm:p-4">
      <PageHeader wrapTitle title={tool.tool} subtitle={`Server ${clip(tool.server, 60)}`} />
      <div className="flex flex-wrap items-center gap-2">
        <Badge tone={tool.changed ? "warning" : "success"} size="xs">{stateWords(tool)}</Badge>
        <Badge tone="neutral" size="xs">{`Class ${tool.klass}`}</Badge>
      </div>
      <p className="break-words text-xs text-foreground">{hintWords(tool.hints).join(". ")}.</p>
      {descriptionNotes(tool).map((n) => (
        <p key={n} className="break-words text-xs text-muted-foreground">{n}</p>
      ))}
      <div className="flex flex-col gap-1">
        <h3 className="text-xs font-bold text-foreground">The text of the tool</h3>
        <pre dir="ltr" className="whitespace-pre-wrap break-words [overflow-wrap:anywhere] [unicode-bidi:isolate] rounded-md border border-border bg-secondary/50 p-2 text-xs text-foreground">
          {shownDescription(tool)}
        </pre>
      </div>
      {mayApprove ? (
        <div>
          <Button variant="primary" size="sm" icon="Check" onClick={onApprove}>Approve</Button>
        </div>
      ) : null}
    </section>
  );
}
