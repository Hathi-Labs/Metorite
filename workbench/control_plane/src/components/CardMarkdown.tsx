/**
 * The marks of an agent's question on a confirmation card (task 4894).
 *
 * A member approves what this card shows, and an agent wrote the text. So this
 * is NOT a Markdown library. A parser drops words that a member never sees: a
 * reference definition, a link title, the info line of a code fence. This reads
 * four marks and draws every other character as written:
 *
 *  - `- item` or `* item` is a list item;
 *  - `# Title` is one strong line;
 *  - `**bold**` and `` `code` ``.
 *
 * So there is no link, no image and no HTML. An address shows whole.
 */
import { Fragment, type ReactNode } from "react";

import { INLINE_CODE_CLASS } from "@/components/markdownComponents";

const ITEM = /^\s*[-*]\s+(\S.*)$/;
const HEADING = /^#{1,6}\s+(\S.*)$/;
// A bold mark stands alone and touches its words. So `2**8`, `3**2`,
// `logs/**/old` and `tmp/**` all stay as written.
const INLINE = /((?<![\w/*])\*\*[^\s*](?:[^*]*[^\s*])?\*\*(?![\w/*])|`[^`]+`)/;

/** One line's text, with bold and code. The split keeps each character. */
function inline(text: string): ReactNode {
  return text.split(INLINE).map((part, i) => {
    if (i % 2 === 0) return <Fragment key={i}>{part}</Fragment>;
    return part.startsWith("`") ? (
      <code key={i} className={INLINE_CODE_CLASS}>{part.slice(1, -1)}</code>
    ) : (
      <strong key={i}>{part.slice(2, -2)}</strong>
    );
  });
}

export default function CardMarkdown({ text }: { text: string }) {
  const blocks: ReactNode[] = [];
  let items: ReactNode[] = [];
  const endList = () => {
    if (items.length === 0) return;
    blocks.push(<ul key={blocks.length} className="list-disc space-y-0.5 pl-4">{items}</ul>);
    items = [];
  };
  for (const line of text.split("\n")) {
    const item = ITEM.exec(line);
    if (item) {
      items.push(<li key={items.length}>{inline(item[1])}</li>);
      continue;
    }
    endList();
    if (!line.trim()) continue;
    const heading = HEADING.exec(line);
    blocks.push(
      <p key={blocks.length} className={heading ? "font-semibold" : undefined}>
        {inline(heading ? heading[1] : line)}
      </p>,
    );
  }
  endList();
  return (
    <div className="space-y-1.5 whitespace-normal" data-card-markdown="">
      {blocks}
    </div>
  );
}
