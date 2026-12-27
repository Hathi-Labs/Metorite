"use client";

/**
 * MarkdownMessage — VS Code Copilot-style rich message renderer.
 *
 * Features:
 *  • Full GitHub-flavoured Markdown (GFM): tables, strikethrough, task lists
 *  • Syntax-highlighted code blocks (token colours, `lib/codeTheme.ts`)
 *  • Terminal blocks with macOS-style chrome (red/yellow/green dots)
 *  • One-click copy button on every code block
 *  • Links: an in-app path opens in this tab, any other URL in a new tab, and
 *    a workspace file in the app's own viewer (`ArtifactLink.tsx`)
 *  • Images: a remote URL loads only on a member's click (`MarkdownImage`)
 *  • Entity pills (opt-in, WS-27bm S9): «names» from the tools as pills
 *  • Collapsible tool-call accordion blocks (mirrors VS Code's "Used tool: …")
 *  • Streaming caret at the end of the last line while the response is in-flight
 */

import { useContext, useMemo, useState, type ReactNode } from "react";
import { useRouter } from "next/navigation";
import ReactMarkdown from "react-markdown";
import remarkGfm from "remark-gfm";
import type { Options as MarkdownOptions } from "react-markdown";
import type { McpStamp } from "@/lib/chatStore";
import remarkTextOnly from "@/lib/remarkTextOnly";
import {
  IMAGE_CLASS,
  INLINE_CODE_CLASS,
  LINK_CLASS,
  MARKDOWN_COMPONENTS,
  OutsideLink,
  nodeText,
} from "@/components/markdownComponents";
import ChatEntityPill from "@/components/ChatEntityPill";
import ChatTaskRef, { TaskWordRef } from "@/components/ChatTaskRef";
import { FencedName } from "@/components/FencedText";
import { ControlLink } from "@/components/ControlLink";
import MarkdownImage from "@/components/MarkdownImage";
import Badge from "@/components/ui/Badge";
import Icon from "@/components/Icon";
import { useOverflowTip } from "@/components/ui/OverflowTip";
import Button from "@/components/ui/Button";
import {
  LOCAL_FILE_ATTR,
  LOCAL_FILE_TIP,
  localFileName,
  markdownUrlTransform,
  remarkLocalFiles,
} from "@/lib/markdownMedia";
import { stripDsmlMarkup } from "@/lib/dsmlMarkup";
import rehypeStreamCaret from "@/lib/streamCaret";
import EntityPill, { isInAppPath } from "@/components/ui/EntityPill";
import { announceInAppLink } from "@/lib/inAppLink";
import { workspaceFileOfHref } from "@/lib/artifactKind";
import ArtifactFileLink from "@/components/ArtifactLink";
import { chipForHref, type LinkChipIndex } from "@/lib/linkChips";
import {
  buildEntityIndex,
  projectIdOfHref,
  type EntityIndex,
} from "@/lib/entityIndex";
import ProjectLinkPill from "@/components/ProjectLinkPill";
import type { TaskRefMode } from "@/lib/projectsAgent";
import type { TaskRefResolver } from "@/lib/taskRefs";
import remarkEntityPills, {
  PILL_ATTR,
  PILL_GROUP_CLASS,
  PILL_NUMBER_ATTR,
  PILL_TEXT_ATTR,
  TASK_REF_AFTER_ATTR,
  TASK_REF_ATTR,
  TASK_WORD_ATTR,
  TASK_WORD_COLON_ATTR,
  TASK_WORD_TITLE_ATTR,
  spaceBeforeBold,
  typedBulletsToList,
} from "@/lib/remarkEntityPills";
import { Prism as SyntaxHighlighter } from "react-syntax-highlighter";
import { CODE_THEME } from "@/lib/codeTheme";
import ThinkingContainer from "@/components/ThinkingContainer";
import CodingTrail from "@/components/studio/CodingTrail";
import { codingSegments, type TrailInsert } from "@/lib/studio/codingTrail";
import { CodingTrailContext } from "@/lib/studio/codingTrailContext";

// ─── Types ───────────────────────────────────────────────────────────────────

export interface ToolEvent {
  id: string;
  name: string;
  args?: Record<string, unknown>;
  result?: string;
  status: "running" | "done" | "error";
  startedAt?: number;
  endedAt?: number;
  /** Number of reasoning blocks that existed when this tool started —
   *  drives chronological interleaving in the ThinkingContainer timeline. */
  reasoningCutoff?: number;
  /** Number of message segments that existed when this tool started (Phase 3b)
   *  — drives segment↔tool interleaving when the runtime sent real ids. */
  segmentCutoff?: number;
  /** CSY-10: the connected MCP server of this tool (`chatStore.McpStamp`). */
  mcp?: McpStamp;
  /** Set when this tool is a call_agent delegation — the target agent name. */
  subAgentName?: string;
  /** Live streaming text from the sub-agent (appended as it streams). */
  subAgentText?: string;
  /** Tool calls made by the sub-agent. */
  subAgentTools?: Array<{id: string; name: string; result?: string; status: "running" | "done" | "error"; args?: Record<string, unknown>}>;
  /** True while the sub-agent is actively streaming. */
  subAgentActive?: boolean;
}

interface MarkdownMessageProps {
  content: string;
  /** The hrefs the tools printed; see `MarkdownBody` (KB-4b). */
  linkChips?: LinkChipIndex;
  streaming?: boolean;
  toolEvents?: ToolEvent[];
  /** Live tool-name status lines for the ThinkingContainer. */
  progressLines?: string[];
  /** HRD-6: the line of a slow step, shown under the running step. */
  progressNotice?: string;
  /** True while the agent run is in progress (drives shimmer/working state). */
  isThinkingActive?: boolean;
  /** CS-1: the message is the placeholder that Send put in the thread (see `ChatMessage.firstLine`). */
  firstLine?: boolean;
  /** CS-3b: the fixed words of the server's phase (see `ChatMessage.phaseWord`). */
  phaseWord?: string;
  /** SBX-21c: a quiet step runs (see `ChatMessage.quietStep`). */
  quietStep?: boolean;
  /** Sequential reasoning blocks — each its own timeline entry. */
  reasoningBlocks?: string[];
  /** Real assistant-message segments (Phase 3b, message-id-native). When
   *  present the LAST segment is the answer body and earlier segments render as
   *  narration in the ThinkingContainer timeline. Absent for id-less runtimes
   *  (litellm/langgraph), which fall back to `content` + folded reasoning. */
  segments?: { id: string; text: string }[];
  /** Invoked when the user clicks an MCQ choice button (```choices block). */
  onChoice?: (choice: string) => void;
  /** Session ID for resolving relative image paths through the workspace file proxy. */
  sessionId?: string;
  /** Optional file path context for resolving relative image src in markdown (e.g. the .md file path). */
  mdFilePath?: string;
  /** Draw the «names» the tools printed as pills, resolved against
   *  `toolEvents` (WS-27bm S9). The chat turns it on for the Projects
   *  assistant only. A document does not. */
  entityPills?: boolean;
  /** The index the caller already built (`MessageBubble`). Absent: built
   *  here from `toolEvents`, so the index is made once either way. */
  entityIndex?: EntityIndex;
  /** Draw a «name» as a quiet emphasis when no pill draws it (owner report,
   *  2026-10-07). The chat turns it on for every agent answer. A document
   *  does not. */
  fences?: boolean;
  /** Draw each bare `#171` as the task pill when it is a task the member can
   *  see (owner report, 2026-10-13). Absent: on with `entityPills`.
   *  `"echo"`: only when the words after it are the task's title. */
  taskRefs?: TaskRefMode;
  /** The chat reply only: the word form `task 171` (task 1595). See
   *  `MarkdownBody`. Absent: off. */
  wordForm?: EntityIndex;
  /** A read's receipt for its step in the trail (`ThinkingContainer`,
   *  spec `projects_ai_chat.md` §24 rule 2). `MessageBubble` supplies it. */
  evidenceFor?: (event: ToolEvent) => React.ReactNode | null;
  /** STU-CHAT: the cards of the turn, for the coding trail of a build thread. Main's trail ignores it. */
  trailInserts?: readonly TrailInsert[];
  /** Task 5843 (§24.13): the step lines of a turn that still works. Each
   *  draws on its own muted line in the flow, under the trail. */
  stepLines?: string[];
  /** Task 5843 (§24.13): the step lines of a finished turn, by segment index
   *  (`splitStepLines().trail`). They draw in the trail, beside their steps. */
  stepTrail?: string[];
}

/**
 * The step lines of a turn that still works (task 5843, §24.13): one muted
 * line each, in the flow under the trail. A status region, so a screen
 * reader says each new line (M9). The role sits on a wrapper: on the `ul` itself
 * it takes away the list, and the items lose their count (QA-1).
 */
function StepLines({ lines }: { lines: string[] }) {
  return (
    <div role="status">
    <ul data-step-lines="" className="mb-3 space-y-1">
      {lines.map((line, i) => (
        <li
          key={i}
          className="flex min-w-0 items-start gap-2 text-xs text-muted-foreground leading-relaxed break-words glass:text-caption"
        >
          <Icon name="CornerDownRight" size={12} className="mt-0.5 shrink-0" aria-hidden />
          <span className="min-w-0">{line}</span>
        </li>
      ))}
    </ul>
    </div>
  );
}

// ─── Constants ────────────────────────────────────────────────────────────────

const TERMINAL_LANGS = new Set([
  "bash", "sh", "shell", "terminal", "console",
  "zsh", "powershell", "cmd", "fish",
]);

// ─── Copy button ─────────────────────────────────────────────────────────────

function CopyButton({ text, label = "Copy" }: { text: string; label?: string }) {
  const [copied, setCopied] = useState(false);
  return (
    <button
      onClick={() =>
        navigator.clipboard.writeText(text).then(() => {
          setCopied(true);
          setTimeout(() => setCopied(false), 1500);
        })
      }
      className="text-[11px] text-muted-foreground hover:text-foreground transition-colors px-2 py-0.5 rounded hover:bg-secondary/60 font-mono"
    >
      {copied ? "✓ Copied" : label}
    </button>
  );
}

// ─── A "text" fence as prose (task 6389, Aroh only) ─────────────────────────
//
// A model can put a reply draft in a ```text fence. The code block then draws
// it in a typewriter font in a box, and a phone member reads a draft as code.
// With the flag on, a fence whose language says "plain text" draws as the
// chat's own prose, and the Copy action stays under it. The flag is
// `NEXT_PUBLIC_CHAT_TEXT_FENCE_PROSE=1`, set only in Aroh's
// `deploy/gcp/env/workbench.env.local.template`. Metorite's deploy never sets
// it, so Metorite draws every fence as a code block, as before.
// Fence: `src/components/textFenceProse.test.tsx`.

/** The fence languages that mean plain text, not code. */
export const PROSE_FENCE_LANGS: ReadonlySet<string> = new Set(["text", "txt", "plaintext"]);

/**
 * True when this build draws a plain-text fence as prose. Read the literal
 * `process.env.NEXT_PUBLIC_CHAT_TEXT_FENCE_PROSE`: Next inlines only that form
 * (`src/lib/publicFlags.test.ts`).
 */
export function textFenceAsProse(): boolean {
  return process.env.NEXT_PUBLIC_CHAT_TEXT_FENCE_PROSE === "1";
}

function ProseFence({ text }: { text: string }) {
  return (
    <div className="my-3 border-l-2 border-border pl-3" data-prose-fence="">
      <div className="whitespace-pre-wrap break-words">{text}</div>
      <div className="mt-1 flex">
        <CopyButton text={text} label="Copy text" />
      </div>
    </div>
  );
}

// ─── Code block ──────────────────────────────────────────────────────────────

function CodeBlock({ lang, code }: { lang: string; code: string }) {
  const isTerminal = TERMINAL_LANGS.has(lang);

  return (
    <div className="my-4 rounded-xl overflow-hidden border border-border/60 bg-background">
      {/* Header bar */}
      <div className="flex items-center justify-between px-3 py-1.5 bg-secondary/80 border-b border-border/60">
        {isTerminal ? (
          <div className="flex items-center gap-1.5">
            <span className="w-2.5 h-2.5 rounded-full bg-destructive/70" />
            <span className="w-2.5 h-2.5 rounded-full bg-cat-12/70" />
            <span className="w-2.5 h-2.5 rounded-full bg-success/70" />
            <span className="ml-2 text-[11px] text-muted-foreground font-mono">{lang}</span>
          </div>
        ) : (
          <span className="text-[11px] text-muted-foreground font-mono">{lang || "code"}</span>
        )}
        <CopyButton text={code} />
      </div>

      {/* Syntax-highlighted code, in theme tokens (`lib/codeTheme.ts`): one
          look in both colour modes, no hex. */}
      <SyntaxHighlighter
        style={CODE_THEME}
        language={lang || "text"}
        PreTag="div"
        customStyle={{
          margin: 0,
          borderRadius: 0,
          background: "transparent",
          fontSize: "0.785rem",
          padding: "1rem",
          lineHeight: "1.6",
        }}
        codeTagProps={{
          style: {
            fontFamily:
              "ui-monospace, SFMono-Regular, 'SF Mono', Consolas, 'Courier New', monospace",
          },
        }}
      >
        {code}
      </SyntaxHighlighter>
    </div>
  );
}

// ─── MCQ choice block ───────────────────────────────────────────────────────
// Renders a ```choices fenced block as clickable buttons. The first non-list
// line (if any) is treated as the question; lines beginning with - or * are
// the selectable options.

function parseChoices(raw: string): { question: string | null; options: string[] } {
  const lines = raw
    .split("\n")
    .map((l) => l.trim())
    .filter(Boolean);
  const dashed = lines.filter((l) => /^[-*]\s+/.test(l));
  if (dashed.length > 0) {
    const firstDashIdx = lines.findIndex((l) => /^[-*]\s+/.test(l));
    const question = firstDashIdx > 0 ? lines.slice(0, firstDashIdx).join(" ") : null;
    const options = dashed.map((l) => l.replace(/^[-*]\s+/, "").trim()).filter(Boolean);
    return { question, options };
  }
  // No dashes — every line is an option.
  return { question: null, options: lines };
}

function ChoiceBlock({
  raw,
  onChoice,
}: {
  raw: string;
  onChoice?: (choice: string) => void;
}) {
  const [picked, setPicked] = useState<string | null>(null);
  const { question, options } = parseChoices(raw);
  if (options.length === 0) return null;

  return (
    <div className="my-3 rounded-xl border border-border/60 bg-card/50 p-3">
      {question && (
        <div className="text-sm font-medium text-foreground mb-2.5">{question}</div>
      )}
      <div className="flex flex-wrap gap-2">
        {options.map((opt) => {
          const isPicked = picked === opt;
          return (
            <button
              key={opt}
              disabled={picked !== null}
              onClick={() => {
                setPicked(opt);
                onChoice?.(opt);
              }}
              className={`text-left text-xs rounded-lg border px-3 py-2 transition-colors ${
                isPicked
                  ? "border-primary/60 bg-primary/10 text-primary"
                  : picked !== null
                  ? "border-border bg-card/40 text-muted-foreground cursor-not-allowed"
                  : "border-border bg-secondary/70 text-foreground hover:border-primary/50 hover:bg-secondary"
              }`}
            >
              {isPicked && <span className="mr-1.5 text-primary">✓</span>}
              {opt}
            </button>
          );
        })}
      </div>
    </div>
  );
}

// ─── Links ──────────────────────────────────────────────────────────────────
//
// An in-app path (`/projects?task=…`) navigates in THIS tab: it is a page of
// the app the member is already in. It is a real anchor (`ControlLink`), so a
// modified click still opens a tab. Every other URL opens in a new tab, with
// `noopener`. A `mailto:` opens the mail client and needs no tab. Colour is the
// `primary` token, never a palette blue (WS-27bm S9).

// `LINK_CLASS` and the link that leaves the app are in `markdownComponents.tsx`.
export { LINK_CLASS };

function InAppLink({ href, children }: { href: string; children?: ReactNode }) {
  const router = useRouter();
  return (
    <ControlLink
      href={href}
      // Each click announces itself first. A push of the URL the page already
      // shows changes nothing, so the second click on one email link did
      // nothing (`lib/inAppLink.ts`, review round 1 P2-b).
      onActivate={() => { announceInAppLink(href); router.push(href); }}
      className={LINK_CLASS}
    >
      {children}
    </ControlLink>
  );
}

function MarkdownLink({ href, children }: { href?: string; children?: ReactNode }) {
  // `markdownUrlTransform` blanks an unsafe target (`javascript:`, `vbscript:`,
  // a `data:` page, `file:`). A link with no target is plain text, so it does
  // not look like a link.
  if (!href) return <>{children}</>;
  // A link to a workspace file opens the app's viewer, never the raw file in
  // a new tab (owner report, 2026-10-16, `components/ArtifactLink.tsx`).
  const file = workspaceFileOfHref(href);
  if (file) return <ArtifactFileLink file={file} className={LINK_CLASS}>{children}</ArtifactFileLink>;
  if (href && isInAppPath(href)) return <InAppLink href={href}>{children}</InAppLink>;
  return <OutsideLink href={href}>{children}</OutsideLink>;
}

// ─── A file on the agent's computer ─────────────────────────────────────────
//
// A `file:///` URL or a `C:\…` / `/c/…` path is not a link: a browser never
// opens it from this page. It draws as one chip with the file name and a Copy
// path button (task 3031). An image path draws the same chip and nothing more.

const IMAGE_FILE = /\.(png|jpe?g|gif|webp|svg|bmp|avif)$/i;

function LocalFileChip({ path }: { path: string }) {
  const [copied, setCopied] = useState(false);
  const copy = () => {
    navigator.clipboard?.writeText(path).then(() => {
      setCopied(true);
      setTimeout(() => setCopied(false), 1500);
    }).catch(() => {});
  };
  // The one tip, from the design system's tip primitive, on the whole chip.
  const { attachLabel, onPointerEnter, onPointerLeave, onFocus, onBlur, tip } = useOverflowTip(
    LOCAL_FILE_TIP,
    { always: true },
  );
  return (
    <span
      ref={attachLabel}
      onPointerEnter={onPointerEnter}
      onPointerLeave={onPointerLeave}
      onFocus={onFocus}
      onBlur={onBlur}
      data-local-file-chip=""
      className="inline-flex max-w-full items-center gap-0.5 align-middle"
    >
      <Badge size="md" icon={IMAGE_FILE.test(path) ? "Image" : "FileText"}
        className="min-w-0 max-w-full">
        <span className="min-w-0 truncate">{localFileName(path)}</span>
        <span className="shrink-0 text-muted-foreground">local file</span>
      </Badge>
      <Button variant="ghost" size="icon-xs" icon={copied ? "Check" : "Copy"}
        aria-label="Copy path" onClick={copy} />
      {tip}
    </span>
  );
}

// ─── The Markdown body ─────────────────────────────────────────────────────
//
// The ONE Markdown renderer for chat content: GFM, the token-styled
// components, code blocks and MCQ choices. `MarkdownMessage` draws the
// answer with it, and `GenerativeUINode` draws its `markdown` node with it
// (WS-27bm S8 visual review: that node used bare ReactMarkdown, so its lists
// had no bullets and its tables no cells).
//
// `entityPills` is opt-in (WS-27bm S9). With it on, `remarkEntityPills` turns
// every «name» and bare email into a pill, and a missing space before a bold
// after a full stop is put back. The pills resolve against `entityIndex`, or
// against the nearest `EntityIndexContext` when no index is passed.
//
// `fences` (owner report, 2026-10-07) is the mode of an agent answer with no
// pills: a «name» draws as a quiet emphasis, and the marks never show. An
// email stays a mailto link. A document keeps its text as written.
//
// `taskRefs` (owner report, 2026-10-13) turns each bare `#171` into the task
// pill, when one task the member can see has that number (`ChatTaskRef.tsx`).
// It is on with `entityPills` unless the caller says otherwise. With
// `entityPills` or `fences` it rides their plugin. `taskRefs={true}` with
// neither (WS-57 TR-5, the task card) runs the plugin in its `names: false`
// mode: only the `#171`s change, and no «mark», email or bullet does. The chat
// always passes `fences`, so its output is the one it was before TR-5
// (fence: `markdownChatGolden.test.ts`). `taskRefResolver` is the store the
// pills read: the card passes its task's root store (`taskRefResolverFor`).
//
// `wordForm` (task 1595) reads the word form `task 171` as well (`taskRefs.ts`
// rule 8). Its value is the index of what the reply used (`lib/turnTasks.ts`). A
// `task 171` links only to one of those, or when a «title» after it fits
// (`TaskWordRef`, owner choice 2026-11-30). It is the chat reply's own mode:
// only `MessageBubble` passes it, and it needs `taskRefs` with `entityPills`
// or `fences`. The card, a generative-UI card and every other caller leave it
// off (fence: `taskRefs.test.ts`).
//
// `projectPills` (WS-57 TR-5) draws a link to `/projects?project=<id>` as the
// project pill, which opens the project. It adds no link to the task.
//
// `inline` draws ONE line of agent text, for a generative-UI field (a list
// item, a callout, a table cell). Only inline Markdown survives: bold,
// italic, strikethrough, inline code and links. Every other element is
// unwrapped to its text, and an image is dropped, so a field can never load a
// remote file or draw a block. The link rules are the ones above, and HTML
// stays text, because this renderer has no `rehype-raw`.
//
// `plainEmails` (WS-57 TR-4) draws a `mailto:` link as its text. The task
// card's description and comments use it, so an @mention such as
// `@asha@example.com` stays the plain text it was before they drew Markdown.
// The chat never passes it. A backslash before the `@` does not stop GFM's
// email autolink, so the link is unwrapped here instead.

/** The elements an `inline` body keeps. Exported for its test. */
export const INLINE_ELEMENTS = ["p", "strong", "em", "del", "code", "a", "span", "br"];

export function MarkdownBody({
  content,
  onChoice,
  sessionId,
  mdFilePath,
  entityPills = false,
  entityIndex,
  fences = false,
  taskRefs,
  wordForm,
  inline = false,
  caret = false,
  plainEmails = false,
  taskRefResolver,
  projectPills = false,
  textOnly = false,
  linkChips,
}: {
  content: string;
  onChoice?: (choice: string) => void;
  sessionId?: string;
  mdFilePath?: string;
  entityPills?: boolean;
  entityIndex?: EntityIndex;
  fences?: boolean;
  /** Absent: the same as `entityPills`. `"echo"`: a bare `#171` links only
   *  when the words after it are the task's title (`taskRefModeForTurn`). */
  taskRefs?: TaskRefMode;
  /** The chat reply only: what it used (`turnIndex`), which turns on the word
   *  form `task 171` (task 1595). Absent for every other caller. */
  wordForm?: EntityIndex;
  inline?: boolean;
  /** Draw the streaming caret at the end of the last line of words
   *  (`lib/streamCaret.ts`). Never after the body: that is a line of its own. */
  caret?: boolean;
  /** Draw a `mailto:` link as plain text. Off everywhere but the task card. */
  plainEmails?: boolean;
  /** The store the `#171` pills read. Absent: the app's store. */
  taskRefResolver?: TaskRefResolver;
  /** Draw a link to a project as the project pill. Off everywhere but the
   *  task card. */
  projectPills?: boolean;
  /** No image and no link: each link draws as its words, on the parsed tree
   *  (`lib/remarkTextOnly.ts`). A report's text sets it. */
  textOnly?: boolean;
  /** The hrefs this message's tools printed (KB-4b). A link in the index
   *  draws as a chip. Absent: no link chips. */
  linkChips?: LinkChipIndex;
}) {
  // DeepSeek's DSML tool-call text never shows (owner report, 2026-10-11).
  // The Router turns it into real tool calls. This catches a message stored
  // before that fix, and a box that serves without the Router.
  const visible = stripDsmlMarkup(content);
  const named = entityPills || fences;
  const refs = !!(taskRefs ?? entityPills) && named;
  // The task card's mode: the `#171`s and nothing else (WS-57 TR-5).
  const refsOnly = taskRefs === true && !named;
  // An orchestrator turn that asked no task agent (review of PR #1156).
  const mustEcho = taskRefs === "echo";
  // While the answer streams, a number may be half typed: no lookup yet.
  const live = !caret;
  const words = wordForm ? { used: wordForm, names: entityIndex } : undefined;
  return (
    <ReactMarkdown
      remarkPlugins={[
        ...(entityPills
          ? [remarkGfm, [remarkEntityPills, { taskRefs: refs, wordForm: words }]]
          : fences
            ? [remarkGfm, [remarkEntityPills, { emails: false, taskRefs: refs, wordForm: words }]]
            : refsOnly
              ? [remarkGfm, [remarkEntityPills, { names: false, emails: false, taskRefs: true }]]
              : [remarkGfm]) as NonNullable<MarkdownOptions["remarkPlugins"]>,
        ...(textOnly ? [remarkTextOnly] : [remarkLocalFiles]),
      ]}
      rehypePlugins={caret ? [rehypeStreamCaret] : []}
      urlTransform={markdownUrlTransform}
      allowedElements={inline ? INLINE_ELEMENTS : undefined}
      unwrapDisallowed={inline}
      components={{
        // The token looks, shared with the kit of a custom screen.
        ...MARKDOWN_COMPONENTS,

        // ── Entity pills (the plugin's `span[data-entity-pill]`) ──
        // `node` is react-markdown's own prop, and must not reach the DOM.
        // eslint-disable-next-line @typescript-eslint/no-unused-vars
        span: ({ node: _node, children, ...rest }) => {
          const attrs = rest as Record<string, unknown>;
          if (typeof attrs[LOCAL_FILE_ATTR] === "string") {
            return <LocalFileChip path={attrs[LOCAL_FILE_ATTR] as string} />;
          }
          if ((refs || refsOnly) && typeof attrs[TASK_REF_ATTR] === "string") {
            return (
              <ChatTaskRef refText={attrs[TASK_REF_ATTR] as string}
                after={String(attrs[TASK_REF_AFTER_ATTR] ?? "")} index={entityIndex}
                scope={sessionId} live={live} resolver={taskRefResolver} mustEcho={mustEcho} />
            );
          }
          if (refs && wordForm && typeof attrs[TASK_WORD_ATTR] === "string") {
            const title = attrs[TASK_WORD_TITLE_ATTR];
            return (
              <TaskWordRef number={attrs[TASK_WORD_ATTR] as string}
                title={typeof title === "string" ? title : undefined}
                colon={attrs[TASK_WORD_COLON_ATTR] !== undefined}
                after={String(attrs[TASK_REF_AFTER_ATTR] ?? "")} used={wordForm.tasks}
                scope={sessionId} live={live} resolver={taskRefResolver} />
            );
          }
          if ((entityPills || fences) && attrs[PILL_ATTR] !== undefined) {
            const number = attrs[PILL_NUMBER_ATTR];
            const text = String(attrs[PILL_TEXT_ATTR] ?? "");
            const n = typeof number === "string" ? number : undefined;
            return entityPills ? (
              <ChatEntityPill text={text} number={n} index={entityIndex} scope={sessionId} live={live} />
            ) : (
              // A `#5 «X»` links when the turn links task numbers (2026-10-19).
              <FencedName text={text} number={n} live={live && refs} scope={sessionId} />
            );
          }
          // A name with no pill is a run of words, and it must wrap like
          // words (owner report, 2026-10-13: a long «task title» and its
          // full stop ran past the right edge of the question card). The
          // group's `whitespace-nowrap` keeps a short PILL with its comma.
          // A word and the mark that touches it never part anyway.
          if (!entityPills && attrs.className === PILL_GROUP_CLASS) return <>{children}</>;
          return <span {...rest}>{children}</span>;
        },

        // An `inline` body draws a paragraph as a block span.
        p: inline
          ? ({ children }) => <span className="block not-first:mt-1">{children}</span>
          : MARKDOWN_COMPONENTS.p,

        // ── Links ──
        a: ({ href, children }) => {
          if (plainEmails && typeof href === "string" && /^mailto:/i.test(href)) {
            return <>{children}</>;
          }
          const project = projectPills ? projectIdOfHref(href) : null;
          if (project) return <ProjectLinkPill id={project} text={nodeText(children)} href={href} />;
          const chip = linkChips ? chipForHref(linkChips, href, nodeText(children)) : null;
          if (chip) {
            return <EntityPill kind="unknown" label={chip.label} href={href} icon={chip.icon} app={chip.app} />;
          }
          return <MarkdownLink href={href}>{children}</MarkdownLink>;
        },

        // ── Images ──
        // A workspace path routes through the gateway file proxy. A remote
        // URL draws as a click-to-load placeholder and loads only on a
        // member's click (`lib/markdownMedia.ts` holds the threat).
        // eslint-disable-next-line @typescript-eslint/no-unused-vars
        img: ({ node: _node, ...props }) => (
          <MarkdownImage
            {...props}
            sessionId={sessionId}
            mdFilePath={mdFilePath}
            className={IMAGE_CLASS}
          />
        ),

        // ── Code (inline + block) ──
        code({ className, children }) {
          const match = /language-(\w+)/.exec(className || "");
          const lang = match ? match[1].toLowerCase() : "";
          const codeString = String(children).replace(/\n$/, "");

          // Block code. react-markdown adds a `language-xxx` class only when a
          // language is specified; a fenced block WITHOUT a language has no
          // class, so also treat any multi-line code as a block — otherwise an
          // unlabeled ``` block renders cramped as inline with literal newlines.
          if (!inline && (match || codeString.includes("\n"))) {
            // MCQ choices block — render interactive buttons instead of code.
            if (lang === "choices") {
              return <ChoiceBlock raw={codeString} onChoice={onChoice} />;
            }
            if (PROSE_FENCE_LANGS.has(lang) && textFenceAsProse()) {
              return <ProseFence text={codeString} />;
            }
            return <CodeBlock lang={lang} code={codeString} />;
          }

          // Inline code
          return (
            <code className={INLINE_CODE_CLASS}>
              {children}
            </code>
          );
        },
      }}
    >
      {entityPills
        ? spaceBeforeBold(typedBulletsToList(visible))
        : fences
          ? typedBulletsToList(visible)
          : visible}
    </ReactMarkdown>
  );
}

// ─── Main component ───────────────────────────────────────────────────────

export default function MarkdownMessage({
  content,
  streaming,
  toolEvents,
  progressLines,
  progressNotice,
  isThinkingActive,
  firstLine,
  phaseWord,
  quietStep,
  reasoningBlocks,
  segments,
  onChoice,
  sessionId,
  mdFilePath,
  entityPills = false,
  entityIndex: givenIndex,
  fences = false,
  taskRefs,
  wordForm,
  evidenceFor,
  linkChips,
  trailInserts,
  stepLines,
  stepTrail,
}: MarkdownMessageProps) {
  // The names this message's tools printed, for the pills (WS-27bm S9).
  const entityIndex = useMemo(
    () => (entityPills ? givenIndex ?? buildEntityIndex(toolEvents) : undefined),
    [entityPills, givenIndex, toolEvents],
  );
  // ── Segment-native rendering (Phase 3c — VS Code parity) ────────────────────
  // Every assistant TEXT segment is answer BODY, rendered inline in
  // chronological order. Assistant text a model emits *before* a tool call
  // ("Here's the current state: … Let me fix this now.") is real answer content
  // the user must see in the chat — NOT disposable narration to bury in the
  // thinking container. Only genuine chain-of-thought
  // (THINKING_TEXT_MESSAGE_CONTENT → reasoningBlocks) and tool calls belong in
  // the ThinkingContainer. This corrects the earlier last-segment-only split
  // that swept pre-tool answer text into the thinking pane.
  //
  // Absent segment ids (litellm/langgraph/legacy rows) → fall back to `content`
  // exactly as before (those runtimes never populated segments).
  const hasSegments = !!(segments && segments.length > 0);
  // STU-CHAT (task 5842): in a Studio build thread the trail is open, and the model's words before
  // each step sit in it, between the steps (D2). The words after the last step are the answer.
  const coding = useContext(CodingTrailContext);
  const split = coding && hasSegments ? codingSegments(segments!, toolEvents ?? []) : null;
  const answerBody = split
    ? (split.answer.map((s) => s.text).filter((t) => t.trim()).join("\n\n")
        || (split.narration.length > 0 ? "" : content))
    : hasSegments
    // Join every non-empty segment in order — the full assistant answer,
    // including any prose emitted between tool calls. Blank a stale trailing
    // empty segment (a tool just opened a new one, no text yet) so nothing
    // flickers. Fall back to `content` if segments somehow hold no text.
    ? (segments!.map((s) => s.text).filter((t) => t.trim()).join("\n\n")
        || content)
    : content;
  // Assistant text is body. Two exceptions draw words in the trail. A step line of a finished turn
  // with the step-line mark (task 5843, §24.13): `MessageBubble` blanks it in `segments` and hands it
  // here, by index, for the trail. And the coding trail of a build thread (STU-CHAT), which is open:
  // the words before each step sit between the steps, with the step line of that segment first.
  const narrationSegments: string[] = split
    ? split.narration.map((t, i) => [stepTrail?.[i] ?? "", t].filter((x) => x.trim()).join("\n\n"))
    : stepTrail ?? [];

  const hasTools =
    (toolEvents && toolEvents.length > 0) ||
    (progressLines && progressLines.length > 0);
  const hasReasoning = !!(reasoningBlocks && reasoningBlocks.length > 0);
  const hasNarration = narrationSegments.some((s) => s.trim().length > 0);
  // Show the ThinkingContainer for the ENTIRE active phase (not just until the
  // first token). The container disappears mid-stream if we gate on content===""
  // — the user sees "Thinking…" flash then nothing while text is still arriving.
  // After completion: keep it only if there are tools, reasoning, or narration.
  const showThinking = isThinkingActive || hasTools || hasReasoning || hasNarration;

  return (
    <div className="text-[12px] sm:text-[13px] text-foreground leading-relaxed min-w-0 glass:text-body glass:sm:text-body glass:leading-normal glass:glass-prose">
      {/* Thinking container — groups the whole working phase (reasoning + tool calls + status) */}
      {showThinking && (
        <div className="mb-3">
          {coding ? (
            <CodingTrail
              build={coding}
              toolEvents={toolEvents ?? []}
              progressLines={progressLines ?? []}
              reasoningBlocks={reasoningBlocks}
              narrationSegments={narrationSegments}
              isActive={!!isThinkingActive}
              firstLine={firstLine}
              phaseWord={phaseWord}
              quietStep={quietStep}
              answerStarted={!!answerBody.trim()}
              evidenceFor={evidenceFor}
              notice={progressNotice}
              inserts={trailInserts}
            />
          ) : (
          <ThinkingContainer
            toolEvents={toolEvents ?? []}
            progressLines={progressLines ?? []}
            reasoningBlocks={reasoningBlocks}
            narrationSegments={narrationSegments}
            isActive={!!isThinkingActive}
            firstLine={firstLine}
            phaseWord={phaseWord}
            quietStep={quietStep}
            answerStarted={!!content?.trim() || (segments ?? []).some((s) => s.text.trim().length > 0)}
            evidenceFor={evidenceFor}
            notice={progressNotice}
          />
          )}
        </div>
      )}

      {stepLines && stepLines.length > 0 && <StepLines lines={stepLines} />}

      {/* Markdown body — the one renderer, shared with GenerativeUINode. */}
      <MarkdownBody
        content={answerBody}
        onChoice={onChoice}
        sessionId={sessionId}
        mdFilePath={mdFilePath}
        entityPills={entityPills}
        entityIndex={entityIndex}
        fences={fences}
        taskRefs={taskRefs}
        wordForm={wordForm}
        linkChips={linkChips}
        // The streaming caret, only once text streams. It draws INSIDE the
        // last line of words. A span here, after the body, drew a lone "|"
        // on its own line between the answer and the next card (2026-10-07).
        caret={!!streaming && answerBody.trim().length > 0}
      />
    </div>
  );
}
