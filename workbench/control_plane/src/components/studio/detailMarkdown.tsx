/**
 * The Markdown that the Detail block draws (task 4884).
 *
 * In the app this is `MarkdownBody`, the one Markdown renderer. The build of
 * the kit of a custom screen (`lib/studio/frameBuild.ts`) resolves this module
 * to `lib/studio/kitMarkdown.tsx`, because the frame has no router and no
 * network. So import it as `@/components/studio/detailMarkdown`. A relative
 * import misses the swap, and the kit build then refuses the closure.
 */
export { MarkdownBody } from "@/components/MarkdownMessage";
