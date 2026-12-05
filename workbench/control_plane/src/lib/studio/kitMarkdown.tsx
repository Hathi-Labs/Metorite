/**
 * The Markdown of a Detail block in the frame of a custom screen (task 4884).
 *
 * The frame build (`frameBuild.ts`, `KIT_MARKDOWN_SHIM`) puts this file in the
 * place of `components/studio/detailMarkdown.tsx`. The app never imports it.
 * It draws GFM with the token looks of `markdownComponents.tsx`, as
 * `MarkdownBody` does, and it adds nothing that needs the app:
 *
 *  - an in-app link is a `next/link`, which the kit build draws with
 *    `kitLink.tsx`. A click asks the parent to open the page;
 *  - a code block is plain text. There is no highlighter and no choice button;
 *  - the frame loads no remote file (`img-src data:` of `FRAME_CSP`). So only
 *    a `data:` image draws, and any other image draws as its alt text;
 *  - HTML stays text, because this renderer has no `rehype-raw`.
 *
 * Fence: `studioKitClosure.test.ts` and `e2e/studio-kit-frame.spec.ts`.
 */
import Link from "next/link";
import ReactMarkdown from "react-markdown";
import remarkGfm from "remark-gfm";

import MarkdownImage from "@/components/MarkdownImage";
import {
  IMAGE_CLASS,
  INLINE_CODE_CLASS,
  LINK_CLASS,
  MARKDOWN_COMPONENTS,
  OutsideLink,
} from "@/components/markdownComponents";
import { stripDsmlMarkup } from "@/lib/dsmlMarkup";
import { isInAppPath } from "@/lib/inAppLink";
import { markdownUrlTransform } from "@/lib/markdownMedia";

export function MarkdownBody({ content }: { content: string }) {
  return (
    <ReactMarkdown
      remarkPlugins={[remarkGfm]}
      urlTransform={markdownUrlTransform}
      components={{
        ...MARKDOWN_COMPONENTS,
        a: ({ href, children }) => {
          // The URL transform blanks an unsafe target. It then reads as words.
          if (!href) return <>{children}</>;
          if (isInAppPath(href)) {
            return <Link href={href} prefetch={false} className={`cc-link ${LINK_CLASS}`}>{children}</Link>;
          }
          return <OutsideLink href={href}>{children}</OutsideLink>;
        },
        img: ({ src, alt }) =>
          typeof src === "string" && /^data:image\//i.test(src)
            ? <MarkdownImage src={src} alt={alt} className={IMAGE_CLASS} />
            : alt ? <span className="text-muted-foreground">{alt}</span> : null,
        code({ className, children }) {
          const text = String(children).replace(/\n$/, "");
          // A block has a language class, or it holds more than one line.
          if (/language-\w+/.test(className ?? "") || text.includes("\n")) {
            return (
              <pre className="my-3 overflow-x-auto scrollbar-thin rounded-lg border border-border/60 bg-background p-3 font-mono text-xs text-foreground">
                <code>{text}</code>
              </pre>
            );
          }
          return <code className={INLINE_CODE_CLASS}>{children}</code>;
        },
      }}
    >
      {stripDsmlMarkup(content)}
    </ReactMarkdown>
  );
}
