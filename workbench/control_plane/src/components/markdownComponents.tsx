/**
 * The token looks of a Markdown element (task 4884).
 *
 * `MarkdownBody` (`MarkdownMessage.tsx`) draws chat and document Markdown, and
 * `lib/studio/kitMarkdown.tsx` draws the rich text of a Detail block in the
 * frame of a custom screen. Both spread this one map, so a heading, a list and
 * a table look the same on each surface. Change a look here, never in a copy.
 *
 * ⚠️ This file imports no router, no chat module and no code highlighter. The
 * kit of a custom screen holds it, and its frame has no network and no router.
 * Fence: `lib/studio/studioKitClosure.test.ts`.
 *
 * `a`, `span`, `img` and `code` are not here. Each surface draws its own.
 */

import type { ReactNode } from "react";
import { type Components } from "react-markdown";
import Icon from "@/components/Icon";
import { externalHost } from "@/lib/inAppLink";

/**
 * A link wraps between words, as plain text does. Only a word that is longer
 * than the line breaks, such as a web address (task 7088). `break-words` and not
 * `anywhere`, as for a table cell below: `anywhere` lets a table squeeze the
 * column of a link until its words break. A wide table scrolls in its own box.
 */
export const LINK_CLASS =
  "text-primary underline underline-offset-2 hover:opacity-80 transition-opacity break-words";

export const INLINE_CODE_CLASS =
  "bg-secondary text-foreground rounded px-1.5 py-0.5 font-mono text-[0.82em] border border-border/50";

export const IMAGE_CLASS = "max-w-full max-h-96 rounded-lg my-3 border border-border/50 object-contain";

/** The words of a link, for the "does it already show the host" test. */
export function nodeText(node: ReactNode): string {
  if (typeof node === "string" || typeof node === "number") return String(node);
  if (Array.isArray(node)) return node.map(nodeText).join("");
  return "";
}

/**
 * A link that is not a page of this app: a `mailto:` or another URL. A
 * `mailto:` opens the mail client and needs no tab. Every other URL opens in a
 * new tab, with `noopener`.
 */
export function OutsideLink({ href, children }: { href: string; children?: ReactNode }) {
  if (href.toLowerCase().startsWith("mailto:")) {
    return <a href={href} className={LINK_CLASS}>{children}</a>;
  }
  // A link to another site says so: an icon, and its host unless the words
  // already show it. A mail subject can carry a link, and the member must see
  // where a link goes before the click (review round 1, P2-a).
  const host = externalHost(href);
  const showHost = host !== null && !nodeText(children).includes(host);
  return (
    <a href={href} target="_blank" rel="noopener noreferrer" className={LINK_CLASS}
      data-external-link={host ?? undefined}>
      {children}
      {host !== null && (
        // `inline-flex` is an atomic inline, so the link's underline stops
        // here, and the host reads as a label, not as more of the link text.
        // A host that is longer than the line breaks inside its label (task 7088).
        <span className="ml-1 inline-flex max-w-full items-center gap-0.5 text-[10px] text-muted-foreground" title={href}>
          <Icon name="ExternalLink" size={10} />
          {showHost ? <span className="min-w-0 break-words">{host}</span> : null}
        </span>
      )}
    </a>
  );
}

// The annotation, not `satisfies`: the kit emits declaration files, and an
// inferred type here cannot be named in one.
export const MARKDOWN_COMPONENTS: Components = {
  // ── Headings ──
  h1: ({ children }) => (
    <h1 className="text-[1.1rem] font-bold text-foreground mt-5 mb-3 pb-1 border-b border-border">
      {children}
    </h1>
  ),
  h2: ({ children }) => (
    <h2 className="text-[1rem] font-semibold text-foreground mt-4 mb-2">
      {children}
    </h2>
  ),
  h3: ({ children }) => (
    <h3 className="text-[0.9rem] font-semibold text-foreground mt-3 mb-1.5">
      {children}
    </h3>
  ),
  h4: ({ children }) => (
    <h4 className="text-sm font-semibold text-foreground mt-2 mb-1">
      {children}
    </h4>
  ),

  // ── Paragraphs & text ──
  p: ({ children }) => <p className="mb-3 last:mb-0 text-foreground">{children}</p>,
  strong: ({ children }) => (
    <strong className="font-semibold text-foreground">{children}</strong>
  ),
  em: ({ children }) => (
    <em className="italic text-foreground">{children}</em>
  ),
  del: ({ children }) => (
    <del className="line-through text-muted-foreground">{children}</del>
  ),

  // ── Lists ──
  ul: ({ children }) => (
    <ul className="mb-3 ml-5 space-y-1 list-disc list-outside marker:text-muted-foreground">
      {children}
    </ul>
  ),
  ol: ({ children }) => (
    <ol className="mb-3 ml-5 space-y-1 list-decimal list-outside marker:text-muted-foreground">
      {children}
    </ol>
  ),
  li: ({ children }) => (
    <li className="text-foreground pl-0.5">{children}</li>
  ),

  // ── Blockquote ──
  blockquote: ({ children }) => (
    <blockquote className="border-l-2 border-border pl-4 my-3 text-muted-foreground italic">
      {children}
    </blockquote>
  ),

  // ── Tables (GFM) ──
  // A table keeps its words whole and scrolls when it is wider than its
  // box. Cells take `break-words` (overflow-wrap: break-word), which
  // breaks a word only when the word alone is wider than the whole
  // box, and does not shrink the table's minimum width. Round 4 used
  // `wrap-anywhere`, which did shrink it, so every table in every chat
  // broke headers and names mid-word ("FINISHE/D"). A table wider
  // than its box scrolls inside `overflow-x-auto`, with the thin bar
  // visible. Cells size from the box itself (`@container`), not from
  // the viewport, so the rail gets the tight padding at any width.
  // Row lines are a TOP border on each body cell, so the line runs
  // under every column (round 4 fixed a `last:` rule that dropped the
  // line under the last column).
  table: ({ children }) => (
    <div className="@container my-4 max-w-full overflow-x-auto scrollbar-thin rounded-lg border border-border/60" role="region" aria-label="Table" tabIndex={0}>
      <table className="w-full text-[12px] sm:text-[13px] border-collapse">{children}</table>
    </div>
  ),
  thead: ({ children }) => (
    <thead className="bg-secondary/60">{children}</thead>
  ),
  th: ({ children }) => (
    <th className="px-2.5 py-1.5 @md:px-4 @md:py-2 text-left text-xs font-semibold text-muted-foreground uppercase tracking-wide break-words">
      {children}
    </th>
  ),
  td: ({ children }) => (
    <td className="px-2.5 py-1.5 @md:px-4 @md:py-2 text-foreground border-t border-border/60 break-words">
      {children}
    </td>
  ),

  // ── GFM task list ──
  // The browser's disabled checkbox draws a black square in light
  // mode. A task list here is read-only, so it draws as an icon.
  input: ({ type, checked }) =>
    type === "checkbox" ? (
      <Icon
        name={checked ? "SquareCheck" : "Square"}
        size={14}
        className={`mr-1 inline-block align-text-bottom ${checked ? "text-primary" : "text-muted-foreground"}`}
        role="img"
        aria-label={checked ? "Done" : "Not done"}
      />
    ) : null,

  // ── HR ──
  hr: () => <hr className="my-5 border-border" />,

  // ── Code block ── the `code` element of each surface draws the block.
  pre: ({ children }) => <>{children}</>,
};
