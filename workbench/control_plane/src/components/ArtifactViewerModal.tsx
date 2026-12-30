"use client";

/**
 * ArtifactViewerModal — renders agent-generated files with type-appropriate fidelity.
 *
 * Rendering matrix:
 *   .md                 → react-markdown + remark-gfm
 *   .report.json        → ReportView (the one report renderer); a file that
 *                         does not parse as a report shows as JSON source
 *   .py .ts .js .sh … → shiki syntax highlighter
 *   .pdf                → react-pdf (pdfjs-dist)
 *   .docx               → mammoth.js (converted to HTML)
 *   .png .jpg .svg …   → <img> with zoom
 *   .csv .txt .log      → plain preformatted text
 *   other               → hex-dump excerpt + download button
 */

import { useCloseOnBarTap } from "@/lib/phoneBarTap";
import Button from "@/components/ui/Button";
import React, { useEffect, useMemo, useRef, useState } from "react";
import ReactMarkdown from "react-markdown";
import remarkGfm from "remark-gfm";
import rehypeRaw from "rehype-raw";
import MarkdownImage from "@/components/MarkdownImage";
import { markdownUrlTransform, rehypeGateRemoteMedia } from "@/lib/markdownMedia";
import { sanitizeDocxHtml } from "@/lib/untrustedHtml";
import SandboxedHtml from "@/components/SandboxedHtml";
import SandboxedReact from "@/components/SandboxedReact";
import SheetView from "@/components/SheetView";
import { iconsUsedIn } from "@/lib/iconSvg";
import SlidesView from "@/components/SlidesView";
import { previewUrl, refusalSentence, type SheetsAnswer } from "@/lib/sheetTable";
import type { SlidesAnswer } from "@/lib/slidesPreview";
import { useShikiTheme } from "@/lib/theme/surfaces";
import {
  canDownloadPdf,
  classifyArtifact,
  extOf,
  type FileOrigin,
  isArchive,
  isRenderable,
  pdfNameFor,
  workspaceFileUrl,
} from "@/lib/artifactKind";
import type { FileEntry } from "./ArtifactSidebar";
import ImageStage, { neighbours } from "@/components/ImageStage";
import { mayRun } from "@/lib/fileHeaders";
import { ReportView } from "@/components/genUITemplates";
import { type Report, parseReportFile, siblingFileUrl } from "@/lib/report";

// ─── Types ────────────────────────────────────────────────────────────────────

interface ArtifactViewerModalProps {
  sessionId: string;
  entry: FileEntry;
  onClose: () => void;
  onDelete?: (entry: FileEntry) => void;
  /** Optional override for the file URL — used by the global artifacts
   *  browser where there is no session workspace. */
  downloadUrl?: string;
  /** Optional override for the save (PUT) URL. */
  saveUrl?: string;
  /** Optional override for the delete URL. */
  deleteUrl?: string;
  /** Read-only viewer: suppress Edit/Save/Delete. Used for external files that
   *  aren't workspace-editable (e.g. inbound email attachments), which only
   *  have a download URL — there is nothing to PUT/DELETE. */
  readOnly?: boolean;
  /**
   * A line that replaces the storage path in the header (the library, AM-2a).
   * With it set, no storage path shows. An empty string shows nothing.
   */
  caption?: string;
  /**
   * Where the file comes from, as the host says: "workspace" for a session
   * workspace or the artifacts registry. Only then may a report draw as a
   * report. Absent means "other", and `readOnly` forces it, so an email
   * attachment never draws as a Metorite report (re-review of #1065).
   */
  origin?: FileOrigin;
  /**
   * The pictures of one chat message, in order. With two or more, the picture
   * viewer draws Back and Next, and the arrow keys and a swipe move between
   * them (task 6230).
   */
  pictures?: readonly FileEntry[];
  /** Show another picture of `pictures`. */
  onNavigate?: (entry: FileEntry) => void;
}

type ViewerState =
  | { status: "loading" }
  | { status: "error"; message: string }
  | { status: "text"; content: string; lang?: string }
  | { status: "markdown"; content: string }
  /** A report file that parsed. `content` is its source, for "Code". */
  | { status: "report"; report: Report; content: string }
  /** A runnable artifact: HTML for the sandbox, or React source to compile. */
  | { status: "rendered"; content: string; kind: "html" | "react" }
  | { status: "image"; url: string }
  | { status: "pdf"; url: string }
  | { status: "docx"; html: string }
  /** A workbook, CSV or TSV that the server parsed (FV-1). */
  | { status: "sheet"; data: SheetsAnswer }
  /** A deck that the server parsed (FV-2). */
  | { status: "deck"; answer: SlidesAnswer }
  /** The server refused the file. `message` is its sentence. */
  | { status: "sheet-refused"; message: string }
  | { status: "binary"; hex: string; filename: string }
  /** A zip: no preview, and the bytes are never fetched for one. */
  | { status: "archive" };

// ─── Helpers ──────────────────────────────────────────────────────────────────

function langFromExt(ext: string): string {
  const map: Record<string, string> = {
    py: "python", ts: "typescript", tsx: "tsx", js: "javascript",
    jsx: "jsx", sh: "bash", bash: "bash", zsh: "bash",
    yaml: "yaml", yml: "yaml", toml: "toml", json: "json",
    sql: "sql", rs: "rust", go: "go", java: "java", c: "c",
    cpp: "cpp", cs: "csharp", rb: "ruby", php: "php",
    html: "html", css: "css", scss: "scss", xml: "xml",
  };
  return map[ext] ?? "plaintext";
}

function toHex(buffer: ArrayBuffer): string {
  const bytes = new Uint8Array(buffer.slice(0, 256));
  const lines: string[] = [];
  for (let i = 0; i < bytes.length; i += 16) {
    const chunk = Array.from(bytes.slice(i, i + 16));
    const hex = chunk.map((b) => b.toString(16).padStart(2, "0")).join(" ");
    const ascii = chunk.map((b) => (b >= 32 && b < 127 ? String.fromCharCode(b) : ".")).join("");
    lines.push(`${i.toString(16).padStart(6, "0")}  ${hex.padEnd(47)}  ${ascii}`);
  }
  return lines.join("\n");
}

function formatBytes(bytes: number): string {
  if (bytes < 1024) return `${bytes} B`;
  if (bytes < 1024 * 1024) return `${(bytes / 1024).toFixed(1)} KB`;
  return `${(bytes / (1024 * 1024)).toFixed(1)} MB`;
}

// ─── Code renderer (shiki) ────────────────────────────────────────────────────

function CodeBlock({ code, lang }: { code: string; lang: string }) {
  const [html, setHtml] = useState<string | null>(null);
  // Shiki ships a closed set of named themes and cannot read our tokens, so a
  // code view names one. With the theming engine retired it follows the colour
  // mode alone — `lib/theme/surfaces.ts` owns which name that is.
  const shikiTheme = useShikiTheme();

  useEffect(() => {
    let cancelled = false;
    (async () => {
      try {
        const { codeToHtml } = await import("shiki");
        const result = await codeToHtml(code, {
          lang,
          theme: shikiTheme,
        });
        if (!cancelled) setHtml(result);
      } catch {
        // Fallback: render plain
        if (!cancelled) setHtml(null);
      }
    })();
    return () => { cancelled = true; };
  }, [code, lang, shikiTheme]);

  if (html) {
    return (
      <div
        className="overflow-x-auto text-sm font-mono leading-relaxed"
        // shiki injects its own background + colors; we strip the wrapper
        // background so our modal background shows through
        style={{ background: "transparent" }}
        dangerouslySetInnerHTML={{ __html: html }}
      />
    );
  }

  // plain fallback
  return (
    <pre className="overflow-x-auto whitespace-pre text-sm font-mono text-foreground leading-relaxed">
      {code}
    </pre>
  );
}

// ─── Markdown renderer ──────────────────────────────────────────────────────

/**
 * An agent-written `.md` file, rendered. The view and the live edit preview
 * both draw through this, so the two cannot disagree about what loads.
 *
 * Raw HTML is allowed (`rehype-raw`), so an attacker who steers the file can
 * write any tag. `rehypeGateRemoteMedia` runs after it and strips the remote
 * fetches raw HTML can make on render. `MarkdownImage` draws a remote image
 * as a click-to-load placeholder. `lib/markdownMedia.ts` holds the threat.
 * Fence: `src/components/markdownImage.test.ts`.
 */
export function ArtifactMarkdown({
  content,
  sessionId,
  mdFilePath,
}: {
  content: string;
  sessionId: string;
  mdFilePath: string;
}) {
  return (
    <ReactMarkdown
      remarkPlugins={[remarkGfm]}
      rehypePlugins={[rehypeRaw, rehypeGateRemoteMedia]}
      urlTransform={markdownUrlTransform}
      components={{
        // A workspace path routes through the file proxy. A remote URL is a
        // click-to-load placeholder.
        // eslint-disable-next-line @typescript-eslint/no-unused-vars
        img: ({ node: _node, ...props }) => (
          <MarkdownImage
            {...props}
            sessionId={sessionId}
            mdFilePath={mdFilePath}
            className="max-w-full rounded"
          />
        ),
        // Open links in a new tab and guard external URLs
        // eslint-disable-next-line @typescript-eslint/no-unused-vars
        a({ node: _node, href, children, ...rest }) {
          const isExternal = href?.startsWith("http");
          return (
            <a
              href={href}
              target={isExternal ? "_blank" : undefined}
              rel={isExternal ? "noreferrer noopener" : undefined}
              {...rest}
            >
              {children}
            </a>
          );
        },
      }}
    >
      {content}
    </ReactMarkdown>
  );
}

// ─── PDF renderer (react-pdf) ─────────────────────────────────────────────────

type PdfComponents = {
  Document: React.ComponentType<{
    file: string;
    onLoadSuccess: (p: { numPages: number }) => void;
    loading?: React.ReactNode;
    error?: React.ReactNode;
    children?: React.ReactNode;
  }>;
  Page: React.ComponentType<{
    pageNumber: number;
    width?: number;
    renderTextLayer?: boolean;
    renderAnnotationLayer?: boolean;
  }>;
};

function PdfViewer({ url }: { url: string }) {
  const [pdf, setPdf] = useState<PdfComponents | null>(null);
  const [loadError, setLoadError] = useState<string | null>(null);
  const [numPages, setNumPages] = useState<number>(0);
  const [page, setPage] = useState(1);

  // Dynamically import react-pdf and configure the worker once.
  // react-pdf 10.x bundles its OWN pdfjs-dist — we must point workerSrc
  // at the worker from THAT bundled copy, not the top-level pdfjs-dist.
  useEffect(() => {
    import("react-pdf")
      .then((mod) => {
        mod.pdfjs.GlobalWorkerOptions.workerSrc = "/pdf.worker.min.mjs";
        setPdf({
          Document: mod.Document as PdfComponents["Document"],
          Page: mod.Page as PdfComponents["Page"],
        });
      })
      .catch((e) => setLoadError(String(e)));
  }, []);

  if (loadError) {
    return <div className="py-8 text-red-400 text-sm">Failed to load PDF renderer: {loadError}</div>;
  }

  if (!pdf) {
    return <div className="flex items-center justify-center h-32 text-muted-foreground text-sm animate-pulse">Loading PDF renderer…</div>;
  }

  const { Document, Page } = pdf;

  return (
    <div className="flex flex-col items-center gap-3">
      <Document
        file={url}
        onLoadSuccess={({ numPages: n }) => { setNumPages(n); setPage(1); }}
        loading={<div className="py-8 text-muted-foreground text-sm">Loading PDF…</div>}
        error={<div className="py-8 text-red-400 text-sm">Failed to load PDF. Try downloading instead.</div>}
      >
        <Page
          pageNumber={page}
          width={Math.min(700, typeof window !== "undefined" ? window.innerWidth - 120 : 700)}
          renderTextLayer={false}
          renderAnnotationLayer={false}
        />
      </Document>
      {numPages > 1 && (
        <div className="flex items-center gap-3 text-sm text-muted-foreground">
          <button
            disabled={page <= 1}
            onClick={() => setPage((p) => p - 1)}
            className="rounded px-2 py-1 bg-secondary hover:bg-secondary disabled:opacity-40 transition-colors"
          >
            ‹ Prev
          </button>
          <span>{page} / {numPages}</span>
          <button
            disabled={page >= numPages}
            onClick={() => setPage((p) => p + 1)}
            className="rounded px-2 py-1 bg-secondary hover:bg-secondary disabled:opacity-40 transition-colors"
          >
            Next ›
          </button>
        </div>
      )}
    </div>
  );
}

// ─── Main component ───────────────────────────────────────────────────────────

export default function ArtifactViewerModal({ sessionId, entry, onClose, onDelete, downloadUrl: externalDownloadUrl, saveUrl: externalSaveUrl, deleteUrl: externalDeleteUrl, readOnly = false, caption, origin = "other", pictures, onNavigate }: ArtifactViewerModalProps) {
  const fileOrigin: FileOrigin = origin === "workspace" && !readOnly ? "workspace" : "other";
  const [state, setState] = useState<ViewerState>({ status: "loading" });
  const [editing, setEditing] = useState(false);
  const [editContent, setEditContent] = useState("");
  const [saving, setSaving] = useState(false);
  const [showPreview, setShowPreview] = useState(false);
  const blobUrlRef = useRef<string | null>(null);

  // Determine if this file type supports inline editing.
  const baseKind = classifyArtifact(entry.name, entry.path, entry.mime_type, fileOrigin);
  // A CSV or TSV shows as a grid, and "Edit as text" opens its source (FV-1).
  const delimited = baseKind === "sheet" && ["csv", "tsv"].includes(extOf(entry.name).toLowerCase());
  const [asText, setAsText] = useState(false);
  const kind = baseKind === "sheet" && asText ? "text" : baseKind;
  const editable =
    !readOnly &&
    (kind === "markdown" || kind === "html" || kind === "react" ||
     kind === "code" || kind === "text" || kind === "report");
  const isMarkdown = kind === "markdown";
  /** Kinds that have a RENDERED view distinct from their source. */
  const renderable = isRenderable(kind);
  // Rendered artifacts open rendered — that is the whole point of opening one.
  // `showSource` flips to the code view without entering edit mode, which is the
  // only way to inspect an artifact on mobile (there is no side panel there).
  const [showSource, setShowSource] = useState(false);
  // Same reason as DocumentPane: a full-page artifact has no props.icons, so
  // resolve the icons its own source references or ccIcon() returns nothing.
  const source = state.status === "rendered" ? state.content : "";
  const icons = useMemo(() => iconsUsedIn(source), [source]);
  const draftIcons = useMemo(() => iconsUsedIn(editContent), [editContent]);

  // Build the file URL and load content
  useEffect(() => {
    let cancelled = false;
    const fileUrl = externalDownloadUrl
      ?? `/api/agent/workspace/${sessionId}/file?path=${encodeURIComponent(entry.path)}`;
    let kind = classifyArtifact(entry.name, entry.path, entry.mime_type, fileOrigin);
    if (kind === "sheet" && asText) kind = "text";

    // Revoke any previous blob URL
    if (blobUrlRef.current) {
      URL.revokeObjectURL(blobUrlRef.current);
      blobUrlRef.current = null;
    }

    if (isArchive(entry.name, entry.mime_type)) {
      setState({ status: "archive" });
      return;
    }

    setState({ status: "loading" });

    (async () => {
      try {
        if (kind === "sheet" || kind === "deck" || kind === "office") {
          // The server parses the file and the answer is the grid or the
          // slides, so the raw bytes are never fetched for one (FV-1, FV-2).
          const preview = await fetch(previewUrl(fileUrl, kind === "deck" ? "slides" : kind === "office" ? "text" : "table"));
          if (preview.status === 422) {
            if (!cancelled) setState({ status: "sheet-refused", message: refusalSentence(await preview.text()) });
            return;
          }
          if (!preview.ok) throw new Error(`HTTP ${preview.status} ${preview.statusText}`);
          if (kind === "office") {
            // FV-4: an OpenDocument text or an older Word file shows as
            // read-only text.
            const { text } = (await preview.json()) as { text: string };
            if (!cancelled) setState({ status: "text", content: text });
          } else if (kind === "deck") {
            const answer = (await preview.json()) as SlidesAnswer;
            if (!cancelled) setState({ status: "deck", answer });
          } else {
            const data = (await preview.json()) as SheetsAnswer;
            if (!cancelled) setState({ status: "sheet", data });
          }
          return;
        }

        const res = await fetch(fileUrl);
        if (!res.ok) throw new Error(`HTTP ${res.status} ${res.statusText}`);

        if (kind === "image") {
          const blob = await res.blob();
          // Task 7262: a blob address has our origin and no policy, so an SVG
          // that a member opens in a new tab would run its script. The file
          // address keeps the policy of the proxy, and it draws the same.
          const url = mayRun(blob.type) ? fileUrl : URL.createObjectURL(blob);
          if (url !== fileUrl) blobUrlRef.current = url;
          if (!cancelled) setState({ status: "image", url });
          return;
        }

        if (kind === "pdf") {
          // The type is ours: a `.pdf` name can carry an HTML body (task 7262).
          const blob = new Blob([await res.arrayBuffer()], { type: "application/pdf" });
          const url = URL.createObjectURL(blob);
          blobUrlRef.current = url;
          if (!cancelled) setState({ status: "pdf", url });
          return;
        }

        if (kind === "binary") {
          const buf = await res.arrayBuffer();
          if (!cancelled) setState({ status: "binary", hex: toHex(buf), filename: entry.name });
          return;
        }

        if (kind === "docx") {
          const buf = await res.arrayBuffer();
          try {
            const mammoth = await import("mammoth");
            const result = await mammoth.convertToHtml({ arrayBuffer: buf });
            // The docx can come from an email or an agent, and the HTML draws
            // inline through dangerouslySetInnerHTML, which skips React's URL
            // check. `sanitizeDocxHtml` is the gate (`lib/untrustedHtml.ts`).
            if (!cancelled) setState({ status: "docx", html: sanitizeDocxHtml(result.value).html });
          } catch (convErr) {
            if (!cancelled) setState({ status: "error", message: `DOCX conversion failed: ${String(convErr)}` });
          }
          return;
        }

        const text = await res.text();
        if (!cancelled) {
          if (kind === "markdown") {
            setState({ status: "markdown", content: text });
          } else if (kind === "report") {
            // A report that does not parse opens as its JSON source: the
            // raw file, never a blank sheet.
            const report = parseReportFile(text, entry.path);
            setState(report ? { status: "report", report, content: text } : { status: "text", content: text, lang: "json" });
          } else if (kind === "html" || kind === "react") {
            setState({ status: "rendered", content: text, kind });
          } else if (kind === "code") {
            setState({ status: "text", content: text, lang: langFromExt(extOf(entry.name)) });
          } else {
            setState({ status: "text", content: text });
          }
          // Pre-populate edit buffer with raw content.
          setEditContent(text);
        }
      } catch (err) {
        if (!cancelled) setState({ status: "error", message: String(err) });
      }
    })();

    return () => {
      cancelled = true;
    };
  // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [sessionId, entry.path, asText]);

  // Clean up blob URLs on unmount
  useEffect(() => {
    return () => {
      if (blobUrlRef.current) URL.revokeObjectURL(blobUrlRef.current);
    };
  }, []);

  // The pictures before and after this one, as the stage draws them. Their
  // `url` stays empty: only the open picture is loaded.
  const pictureAt = (step: -1 | 1) => {
    const around = neighbours(
      { attachment_id: entry.path },
      pictures?.map((f) => ({ attachment_id: f.path })),
    );
    const hit = step < 0 ? around.prev : around.next;
    const to = hit ? pictures?.find((f) => f.path === hit.attachment_id) : undefined;
    return to ? { attachment_id: to.path, name: to.name, url: "" } : null;
  };

  // A bar tap closes the viewer, as Escape does (MOB-9).
  useCloseOnBarTap(onClose);

  // Close on Escape
  useEffect(() => {
    const handler = (e: KeyboardEvent) => { if (e.key === "Escape") onClose(); };
    window.addEventListener("keydown", handler);
    return () => window.removeEventListener("keydown", handler);
  }, [onClose]);

  // A Download button names `download`, so the proxy sends the raw bytes and
  // never the rendered page (`rendersAsPage`, 2026-10-16).
  const downloadUrl = externalDownloadUrl
    ?? workspaceFileUrl(sessionId, entry.path, { download: true });
  // WS-27bm S8: a session's Markdown or HTML file also downloads as a PDF.
  // A file from the global artifacts browser (`externalDownloadUrl`) has no
  // session route to convert it, so it keeps the raw download only.
  const pdfUrl =
    !externalDownloadUrl && canDownloadPdf(kind)
      ? workspaceFileUrl(sessionId, entry.path, { pdf: true })
      : null;
  // A report's PDF sits beside it. The /artifacts browser reads files through
  // a route of its own, so the PDF goes through that route too.
  const reportPdfUrl = (report: Report): string | null => {
    if (!report.pdf) return null;
    return externalDownloadUrl
      ? siblingFileUrl(externalDownloadUrl, report.pdf)
      : workspaceFileUrl(sessionId, report.pdf, { download: true });
  };
  const deletable =
    !readOnly && !externalDownloadUrl && (
      entry.path.startsWith("inputs/") ||
      entry.path.startsWith("outputs/") ||
      entry.path.startsWith("agent-data/")
    );

  const handleDelete = async () => {
    if (!confirm(`Delete "${entry.name}"?\n\nThis cannot be undone.`)) return;
    try {
      const delUrl = externalDeleteUrl
        ?? `/api/agent/workspace/${sessionId}/file?path=${encodeURIComponent(entry.path)}`;
      const res = await fetch(delUrl, { method: "DELETE" });
      if (!res.ok) throw new Error(`HTTP ${res.status}`);
      onDelete?.(entry);
      onClose();
    } catch (err) {
      alert(`Failed to delete: ${err instanceof Error ? err.message : String(err)}`);
    }
  };

  const handleStartEdit = () => {
    // Grab raw content from current state.
    if (state.status === "markdown" || state.status === "text" || state.status === "report") {
      setEditContent(state.content);
    }
    setEditing(true);
    setShowPreview(false);
  };

  const handleCancelEdit = () => {
    setEditing(false);
    setShowPreview(false);
  };

  const handleTogglePreview = () => {
    setShowPreview((p) => !p);
  };

  const handleSave = async () => {
    setSaving(true);
    try {
      const saveUrl = externalSaveUrl
        ?? `/api/agent/workspace/${sessionId}/file?path=${encodeURIComponent(entry.path)}`;
      const res = await fetch(saveUrl, {
        method: "PUT",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ content: editContent, encoding: "utf-8" }),
      });
      if (!res.ok) {
        const err = await res.text();
        throw new Error(`HTTP ${res.status}: ${err}`);
      }
      // Refresh state with new content.
      const kind = classifyArtifact(entry.name, entry.path, entry.mime_type, fileOrigin);
      if (kind === "markdown") {
        setState({ status: "markdown", content: editContent });
      } else if (kind === "report") {
        // A saved report draws again. If the edit broke it, the JSON shows.
        const report = parseReportFile(editContent, entry.path);
        setState(report ? { status: "report", report, content: editContent } : { status: "text", content: editContent, lang: "json" });
      } else if (kind === "html" || kind === "react") {
        setState({ status: "rendered", content: editContent, kind });
      } else if (kind === "code") {
        setState({ status: "text", content: editContent, lang: langFromExt(extOf(entry.name)) });
      } else {
        setState({ status: "text", content: editContent });
      }
      setEditing(false);
    } catch (err) {
      alert(`Failed to save: ${err instanceof Error ? err.message : String(err)}`);
    } finally {
      setSaving(false);
    }
  };

  return (
    /* Backdrop */
    <div
      className="fixed inset-0 z-[60] flex items-center justify-center bg-black/70 backdrop-blur-sm"
      onClick={(e) => { if (e.target === e.currentTarget) onClose(); }}
    >
      {/* Modal — full-width on mobile, constrained on desktop. pb-safe protects against iOS rounded corners. */}
      <div className={`relative flex flex-col w-full ${kind === "image" ? "h-[92dvh] max-h-[92dvh] max-w-[96vw] max-sm:h-full max-sm:max-h-full max-sm:max-w-full" : "max-w-4xl max-h-[90vh]"} sm:rounded-lg border-0 sm:border border-border bg-background shadow-2xl overflow-hidden sm:mx-4 glass:sm:rounded-[22px] glass:sm:border-transparent glass:glass-surface`}>
        {/* Header */}
        {/* On a phone the name and the close button take the first row and the
            actions wrap to a second one. At 390 wide the one-row header cut
            the name to two letters (S8 visual review). */}
        <div className="flex flex-wrap items-center gap-x-3 gap-y-2 border-b border-border px-4 py-3 shrink-0 glass:border-transparent">
          <div className="order-1 flex min-w-0 flex-1 basis-40 items-center gap-2">
            <span className="min-w-0 truncate text-sm font-semibold text-foreground" title={entry.name}>{entry.name}</span>
            {caption === undefined ? (
              <span className="text-xs text-muted-foreground truncate hidden sm:block">{entry.path}</span>
            ) : caption ? (
              <span className="text-xs text-muted-foreground truncate">{caption}</span>
            ) : null}
            {/* A file that a link opened has no known size (`ArtifactLink.tsx`). */}
            {entry.size > 0 && (
              <span className="shrink-0 whitespace-nowrap text-xs text-muted-foreground">· {formatBytes(entry.size)}</span>
            )}
          </div>
          <div className="order-3 flex w-full flex-wrap items-center gap-2 sm:order-2 sm:w-auto sm:shrink-0">
            {editing ? (
              <>
                {(isMarkdown || renderable) && (
                  <button
                    onClick={handleTogglePreview}
                    className={`rounded px-2 py-1 text-xs glass:rounded-full glass:px-3 glass:text-caption transition-colors ${
                      showPreview
                        ? "bg-primary/10 text-primary"
                        : "bg-secondary text-muted-foreground hover:text-foreground"
                    }`}
                    title={showPreview ? "Hide preview" : "Show live preview"}
                  >
                    {showPreview ? "Hide Preview" : "Preview"}
                  </button>
                )}
                <button
                  onClick={handleSave}
                  disabled={saving}
                  className="rounded px-2 py-1 text-xs glass:rounded-full glass:px-3 glass:text-caption text-success bg-secondary hover:bg-success/10 transition-colors disabled:opacity-50"
                >
                  {saving ? "Saving…" : "Save"}
                </button>
                <button
                  onClick={handleCancelEdit}
                  disabled={saving}
                  className="rounded px-2 py-1 text-xs glass:rounded-full glass:px-3 glass:text-caption text-muted-foreground bg-secondary hover:bg-secondary hover:text-foreground transition-colors"
                >
                  Cancel
                </button>
              </>
            ) : (
              <>
                {(renderable || state.status === "report") && (
                  <button
                    onClick={() => setShowSource((v) => !v)}
                    className="rounded px-2 py-1 text-xs glass:rounded-full glass:px-3 glass:text-caption text-muted-foreground bg-secondary hover:bg-secondary hover:text-foreground transition-colors"
                    title={showSource ? "Show the rendered artifact" : "Show the source"}
                  >
                    {showSource ? "Preview" : "Code"}
                  </button>
                )}
                <a
                  href={downloadUrl}
                  download={entry.name}
                  className="rounded px-2 py-1 text-xs glass:rounded-full glass:px-3 glass:text-caption text-muted-foreground bg-secondary hover:bg-secondary hover:text-foreground transition-colors"
                >
                  Download
                </a>
                {pdfUrl && (
                  <a
                    href={pdfUrl}
                    download={pdfNameFor(entry.name)}
                    className="rounded px-2 py-1 text-xs glass:rounded-full glass:px-3 glass:text-caption text-muted-foreground bg-secondary hover:bg-secondary hover:text-foreground transition-colors"
                  >
                    Download PDF
                  </a>
                )}
                {delimited && !readOnly && (
                  <button
                    onClick={() => setAsText((v) => !v)}
                    className="rounded px-2 py-1 text-xs glass:rounded-full glass:px-3 glass:text-caption text-muted-foreground bg-secondary hover:bg-secondary hover:text-foreground transition-colors"
                    title={asText ? "Show the grid" : "Show the file as text, to edit it"}
                  >
                    {asText ? "Show grid" : "Edit as text"}
                  </button>
                )}
                {editable && (
                  <button
                    onClick={handleStartEdit}
                    className="rounded px-2 py-1 text-xs glass:rounded-full glass:px-3 glass:text-caption text-primary bg-secondary hover:bg-primary/10 transition-colors"
                    title="Edit file"
                  >
                    Edit
                  </button>
                )}
                {deletable && (
                  <button
                    onClick={handleDelete}
                    className="rounded px-2 py-1 text-xs glass:rounded-full glass:px-3 glass:text-caption text-destructive bg-secondary hover:bg-destructive/10 transition-colors"
                    title="Delete file"
                  >
                    Delete
                  </button>
                )}
              </>
            )}
          </div>
          <Button variant="ghost" size="icon-xs" icon="X" layout="" onClick={onClose} title="Close" aria-label={`Close ${entry.name}`} className="order-2 shrink-0 text-muted-foreground hover:text-foreground sm:order-3" />
        </div>

        {/* Body — pb-safe keeps content above iOS home indicator */}
        <div className={`flex-1 min-h-0 pb-safe ${kind === "image" ? "flex flex-col overflow-hidden" : "overflow-auto p-6"}`}>
          {editing ? (
            (isMarkdown || renderable) && showPreview ? (
              /* ═══ Markdown split view: editor (left) + live preview (right) ═══ */
              <div className="grid grid-cols-1 md:grid-cols-2 gap-4 h-full min-h-[45vh]">
                {/* Left: raw markdown editor */}
                <div className="flex flex-col min-h-0">
                  <div className="text-[10px] text-muted-foreground mb-1.5 font-medium uppercase tracking-wide">
                    Markdown Source
                  </div>
                  <textarea
                    value={editContent}
                    onChange={(e) => setEditContent(e.target.value)}
                    className="flex-1 min-h-[35vh] resize-none rounded border border-border bg-card p-4 text-sm font-mono text-foreground focus:outline-none focus:ring-2 focus:ring-primary/50"
                    spellCheck={false}
                    placeholder="Edit markdown…"
                  />
                </div>
                {/* Right: live rendered preview */}
                <div className="flex flex-col min-h-0 overflow-auto">
                  <div className="text-[10px] text-muted-foreground mb-1.5 font-medium uppercase tracking-wide">
                    Rendered Preview
                  </div>
                  <div className="flex-1 rounded border border-border bg-card/60 p-4 overflow-auto cc-prose prose max-w-none
                    prose-headings:font-semibold prose-headings:text-foreground
                    prose-h1:text-xl prose-h2:text-lg prose-h3:text-base
                    prose-p:text-foreground prose-p:leading-7 prose-p:text-sm
                    prose-a:text-primary prose-a:no-underline hover:prose-a:underline
                    prose-strong:text-foreground prose-em:text-foreground
                    prose-code:text-foreground prose-code:bg-secondary prose-code:px-1 prose-code:py-0.5 prose-code:rounded prose-code:text-xs prose-code:font-mono prose-code:before:content-none prose-code:after:content-none
                    prose-pre:bg-card prose-pre:border prose-pre:border-border prose-pre:text-foreground prose-pre:text-xs
                    prose-blockquote:border-border prose-blockquote:text-muted-foreground
                    prose-hr:border-border
                    prose-li:text-foreground prose-li:marker:text-muted-foreground prose-li:text-sm
                    prose-table:text-xs prose-thead:border-border prose-tbody:border-border
                    prose-th:text-foreground prose-td:text-muted-foreground
                    prose-img:rounded prose-img:mx-auto prose-img:max-w-full"
                  >
                    {renderable ? (
                      editContent.trim() ? (
                        state.status === "rendered" && state.kind === "react" ? (
                          <SandboxedReact code={editContent} iconNames={draftIcons} />
                        ) : (
                          <SandboxedHtml html={editContent} iconNames={draftIcons} />
                        )
                      ) : (
                        <p className="text-muted-foreground text-sm italic">
                          Start typing to see a live preview…
                        </p>
                      )
                    ) : editContent.trim() ? (
                      <ArtifactMarkdown
                        content={editContent}
                        sessionId={sessionId}
                        mdFilePath={entry.path}
                      />
                    ) : (
                      <p className="text-muted-foreground text-sm italic">
                        Start typing to see a live preview…
                      </p>
                    )}
                  </div>
                </div>
              </div>
            ) : (
              /* ═══ Plain textarea (non-markdown or preview off) ═══ */
              <textarea
                value={editContent}
                onChange={(e) => setEditContent(e.target.value)}
                className="w-full h-full min-h-[40vh] resize-y rounded border border-border bg-card p-4 text-sm font-mono text-foreground focus:outline-none focus:ring-2 focus:ring-primary/50"
                spellCheck={false}
                placeholder={isMarkdown ? "Edit markdown…  Click Preview to see rendered output." : "Edit file content…"}
              />
            )
          ) : (
            <>
          {state.status === "loading" && (
            <div className="flex items-center justify-center h-32">
              <div className="text-sm text-muted-foreground animate-pulse">Loading…</div>
            </div>
          )}

          {state.status === "error" && (
            <div className="rounded border border-red-900/50 bg-red-950/30 p-4 text-sm text-red-400">
              {state.message}
            </div>
          )}

          {state.status === "rendered" && !showSource && (
            // -mx-6 -my-6 cancels the modal body padding: a full-page artifact
            // should use the whole sheet, which matters most on a phone.
            <div className="-mx-6 -my-6 h-full min-h-[60vh]">
              {state.kind === "html" ? (
                <SandboxedHtml html={state.content} iconNames={icons} chromeless />
              ) : (
                <SandboxedReact code={state.content} iconNames={icons} chromeless />
              )}
            </div>
          )}

          {state.status === "rendered" && showSource && (
            <CodeBlock
              code={state.content}
              lang={state.kind === "html" ? "html" : "tsx"}
            />
          )}

          {state.status === "report" && !showSource && (
            <ReportView report={state.report} pdfUrl={reportPdfUrl(state.report)} />
          )}

          {state.status === "report" && showSource && (
            <CodeBlock code={state.content} lang="json" />
          )}

          {state.status === "markdown" && (
            <div className="cc-prose prose max-w-none
              prose-headings:font-semibold prose-headings:text-foreground
              prose-h1:text-2xl prose-h2:text-xl prose-h3:text-lg
              prose-p:text-foreground prose-p:leading-7
              prose-a:text-primary prose-a:no-underline hover:prose-a:underline
              prose-strong:text-foreground prose-em:text-foreground
              prose-code:text-foreground prose-code:bg-secondary prose-code:px-1 prose-code:py-0.5 prose-code:rounded prose-code:text-sm prose-code:font-mono prose-code:before:content-none prose-code:after:content-none
              prose-pre:bg-card prose-pre:border prose-pre:border-border prose-pre:text-foreground prose-pre:text-sm
              prose-blockquote:border-border prose-blockquote:text-muted-foreground
              prose-hr:border-border
              prose-li:text-foreground prose-li:marker:text-muted-foreground
              prose-table:text-sm prose-thead:border-border prose-tbody:border-border
              prose-th:text-foreground prose-td:text-muted-foreground
              prose-img:rounded prose-img:mx-auto"
            >
              <ArtifactMarkdown
                content={state.content}
                sessionId={sessionId}
                mdFilePath={entry.path}
              />
            </div>
          )}

          {state.status === "text" && state.lang && (
            <CodeBlock code={state.content} lang={state.lang} />
          )}

          {state.status === "text" && !state.lang && (
            <pre className="whitespace-pre-wrap text-sm font-mono text-foreground leading-relaxed">
              {state.content}
            </pre>
          )}

          {state.status === "image" && (
            // The one picture viewer, shared with the task pictures (task 6230).
            <ImageStage
              file={{ attachment_id: entry.path, name: entry.name, url: state.url }}
              prev={pictureAt(-1)}
              next={pictureAt(1)}
              onNavigate={(p) => {
                const to = pictures?.find((f) => f.path === p.attachment_id);
                if (to) onNavigate?.(to);
              }}
            />
          )}

          {state.status === "pdf" && (
            <PdfViewer url={state.url} />
          )}

          {state.status === "docx" && (
            <div
              className="cc-prose prose prose-sm max-w-none overflow-x-auto"
              dangerouslySetInnerHTML={{ __html: state.html }}
            />
          )}

          {state.status === "sheet" && <SheetView data={state.data} />}

          {state.status === "deck" && <SlidesView answer={state.answer} />}

          {state.status === "sheet-refused" && (
            <div className="flex flex-col gap-3">
              <p className="text-sm text-foreground">{state.message}</p>
              <a
                href={downloadUrl}
                download={entry.name}
                className="self-start rounded px-3 py-1.5 text-sm bg-secondary hover:bg-secondary text-foreground transition-colors"
              >
                Download file
              </a>
            </div>
          )}

          {state.status === "archive" && (
            <div className="flex flex-col gap-3">
              <p className="text-xs text-muted-foreground">
                A zip file has no preview. Download it to open it.
              </p>
              <a
                href={downloadUrl}
                download={entry.name}
                className="self-start rounded px-3 py-1.5 text-sm bg-secondary hover:bg-secondary text-foreground transition-colors"
              >
                Download file
              </a>
            </div>
          )}

          {state.status === "binary" && (
            <div className="flex flex-col gap-3">
              <p className="text-xs text-muted-foreground">
                Binary file — showing first 256 bytes as hex
              </p>
              <pre className="overflow-x-auto text-xs font-mono text-muted-foreground bg-card rounded p-3 leading-relaxed">
                {state.hex}
              </pre>
              <a
                href={downloadUrl}
                download={entry.name}
                className="self-start rounded px-3 py-1.5 text-sm bg-secondary hover:bg-secondary text-foreground transition-colors"
              >
                Download file
              </a>
            </div>
          )}
            </>
          )}
        </div>
      </div>
    </div>
  );
}
