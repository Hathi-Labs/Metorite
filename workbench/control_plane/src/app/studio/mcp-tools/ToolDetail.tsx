/**
 * The detail of one tool on `/studio/mcp-tools` (WS-STU B1b-4).
 *
 * The rule of this screen: the member sees ALL of the text that they approve.
 * So the description draws whole, on the page, with no height limit and no
 * scroll box of its own. B1b-6 S3: the title and both schemas show too. A
 * schema can be 32 KB, so each one scrolls inside a bounded box. Approve sits BELOW the text, the hints and the notes,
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
import {
  CHANGED_UNDER, SHOW_NEW, WAIT_TO_APPROVE, clip, descriptionNotes, hintWords, shownDescription, stateWords, whyNotApprovable, NO_INPUT_SCHEMA, NO_OUTPUT_SCHEMA, NO_TITLE, schemaOverflow, scrollNote, type McpTool,
} from "@/lib/studio/mcpToolsModel";

export function ToolDetail({ tool, mayApprove, changed, waiting, onApprove, onShowNew }: {
  tool: McpTool;
  mayApprove: boolean;
  /** The text changed after the member opened it. Approve is then gone. */
  changed: boolean;
  /** A refresh, an approve or a read runs. Approve is then off. */
  waiting: boolean;
  onApprove: () => void;
  /** The member asks to read the new text. */
  onShowNew: () => void;
}) {
  const why = whyNotApprovable(tool);
  return (
    <section aria-label="The tool to read" className="flex flex-col gap-3 p-3 sm:p-4">
      <PageHeader wrapTitle title={tool.tool} subtitle={`Server ${clip(tool.server, 60)}`} />
      {changed ? (
        <div className="flex flex-col items-start gap-2">
          <p role="alert" className="break-words text-xs text-destructive">{CHANGED_UNDER}</p>
          <Button variant="secondary" size="sm" icon="ArrowDown" onClick={onShowNew}>{SHOW_NEW}</Button>
        </div>
      ) : null}
      <div className="flex flex-wrap items-center gap-2">
        <Badge tone={tool.changed ? "warning" : "success"} size="xs">{stateWords(tool)}</Badge>
        <Badge tone="neutral" size="xs">{`Class ${tool.klass}`}</Badge>
      </div>
      <p className="break-words text-xs text-foreground">{hintWords(tool.hints).join(". ")}.</p>
      {descriptionNotes(tool).map((n) => (
        <p key={n} className="break-words text-xs text-muted-foreground">{n}</p>
      ))}
      <div className="flex flex-col gap-1">
        <h3 className="text-xs font-bold text-foreground">The title</h3>
        <p dir="ltr" className="whitespace-pre-wrap break-words text-xs text-foreground [unicode-bidi:isolate]">{tool.title ? tool.title : NO_TITLE}</p>
      </div>
      <div className="flex flex-col gap-1">
        <h3 className="text-xs font-bold text-foreground">The text of the tool</h3>
        <pre dir="ltr" className="whitespace-pre-wrap break-words [overflow-wrap:anywhere] [unicode-bidi:isolate] rounded-md border border-border bg-secondary/50 p-2 text-xs text-foreground">
          {shownDescription(tool)}
        </pre>
      </div>
      <Schema heading="The input schema" text={tool.inputSchema} none={NO_INPUT_SCHEMA} />
      <Schema heading="The output schema" text={tool.outputSchema} none={NO_OUTPUT_SCHEMA} />
      {why ? <p role="status" className="break-words text-xs text-destructive">{why}</p> : null}
      {mayApprove && !changed && !why ? (
        <div className="flex flex-col items-start gap-1">
          <Button variant="primary" size="sm" icon="Check" disabled={waiting} onClick={onApprove}>Approve</Button>
          {waiting ? <p className="text-xs text-muted-foreground">{WAIT_TO_APPROVE}</p> : null}
        </div>
      ) : null}
    </section>
  );
}

/** One schema as pretty JSON, plain text. It scrolls inside a bounded box, so 32 KB never pushes Approve out of reach. */
function Schema({ heading, text, none }: { heading: string; text: string | null; none: string }) {
  const lines = schemaOverflow(text);
  return (
    <div className="flex flex-col gap-1">
      <h3 className="text-xs font-bold text-foreground">{heading}</h3>
      {text === null ? (
        <p className="text-xs text-muted-foreground">{none}</p>
      ) : (
        <pre dir="ltr" tabIndex={0} aria-label={heading} className="max-h-64 overflow-auto whitespace-pre-wrap break-words [overflow-wrap:anywhere] [unicode-bidi:isolate] rounded-md border border-border bg-secondary/50 p-2 font-mono text-xs text-foreground">
          {text}
        </pre>
      )}
      {lines !== null ? <p className="text-xs text-muted-foreground">{scrollNote(lines)}</p> : null}
    </div>
  );
}
