/**
 * The Markdown of an agent's question on a confirmation card (task 4894).
 *
 * A member approves what this card shows, and an agent wrote the text. So it
 * is a small renderer that hides nothing:
 *
 *  - a link draws as its words and then its whole address, and it is no link;
 *  - a remote image loads only on a click (`MarkdownImage`);
 *  - HTML stays text, because there is no `rehype-raw`.
 */
import ReactMarkdown from "react-markdown";

import MarkdownImage from "@/components/MarkdownImage";
import { IMAGE_CLASS, INLINE_CODE_CLASS } from "@/components/markdownComponents";
import { markdownUrlTransform } from "@/lib/markdownMedia";

/** A heading on a card is one strong line, never a large title. */
const heading = ({ children }: { children?: React.ReactNode }) => (
  <p className="font-semibold">{children}</p>
);

export default function CardMarkdown({ text }: { text: string }) {
  return (
    <div className="space-y-1.5 whitespace-normal" data-card-markdown="">
      <ReactMarkdown
        urlTransform={markdownUrlTransform}
        components={{
          p: ({ children }) => <p className="whitespace-pre-line">{children}</p>,
          ul: ({ children }) => <ul className="list-disc space-y-0.5 pl-4">{children}</ul>,
          ol: ({ children, start }) => (
            <ol className="list-decimal space-y-0.5 pl-4" start={start}>{children}</ol>
          ),
          h1: heading,
          h2: heading,
          h3: heading,
          h4: heading,
          h5: heading,
          h6: heading,
          a: ({ href, children }) =>
            !href || String(children) === href ? <>{children}</> : <>{children} ({href})</>,
          img: ({ src, alt }) => <MarkdownImage src={src} alt={alt} className={IMAGE_CLASS} />,
          code: ({ children }) => <code className={INLINE_CODE_CLASS}>{children}</code>,
          pre: ({ children }) => <pre className="whitespace-pre-wrap break-words">{children}</pre>,
        }}
      >
        {text}
      </ReactMarkdown>
    </div>
  );
}
