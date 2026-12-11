"use client";

/**
 * One kept file at its own address, `/artifacts/<id>` (WS-60 AM-2a). The viewer
 * reads the content route, so the file opens when its chat is gone. A file that
 * belongs to no one the member may read, or that does not exist, shows "not
 * found", and the page tells no more (the gateway answers 404 for both).
 */

import { useParams, useRouter } from "next/navigation";
import { useEffect, useState } from "react";

import { AppTopBar } from "@/components/AppTopBar";
import ArtifactViewerModal from "@/components/ArtifactViewerModal";
import Button from "@/components/ui/Button";
import Icon from "@/components/Icon";
import { Skeleton } from "@/components/ui/Skeleton";
import { contentUrl, fromChatLabel, viewerEntry, type LibraryRow } from "@/lib/artifactLibrary";

type Found = { status: "loading" } | { status: "missing" } | { status: "error" } | { status: "ready"; row: LibraryRow };

export default function ArtifactPage() {
  const { id } = useParams<{ id: string }>();
  const router = useRouter();
  const [found, setFound] = useState<Found>({ status: "loading" });
  const [attempt, setAttempt] = useState(0);

  /* eslint-disable react-hooks/set-state-in-effect */
  useEffect(() => {
    let live = true;
    setFound({ status: "loading" });
    fetch(`/api/artifacts/${encodeURIComponent(id)}`, { cache: "no-store" })
      .then(async (res) => {
        if (!live) return;
        if (res.status === 404) return setFound({ status: "missing" });
        if (!res.ok) return setFound({ status: "error" });
        setFound({ status: "ready", row: (await res.json()) as LibraryRow });
      })
      .catch(() => live && setFound({ status: "error" }));
    return () => {
      live = false;
    };
  }, [id, attempt]);
  /* eslint-enable react-hooks/set-state-in-effect */

  const row = found.status === "ready" ? found.row : null;
  return (
    <div className="flex h-full flex-col">
      <AppTopBar
        title="Artifacts"
        subtitle={row ? row.title : undefined}
        back={{ href: "/artifacts", label: "Back to Artifacts" }}
      />
      <div className="min-h-0 flex-1">
        {found.status === "loading" ? (
          <div className="space-y-2 p-4" data-library-state="loading">
            <Skeleton className="h-5 w-64" />
            <Skeleton className="h-40 w-full" />
          </div>
        ) : found.status === "missing" ? (
          <div className="flex h-full flex-col items-center justify-center gap-2 p-6 text-center" data-library-state="missing">
            <Icon name="File" size={24} className="text-muted-foreground/60" />
            <p className="text-sm font-medium text-foreground">File not found</p>
            <p className="max-w-xs text-xs text-muted-foreground">It may have been removed, or you may not have access to it.</p>
            <Button variant="secondary" size="sm" onClick={() => router.push("/artifacts")}>Back to Artifacts</Button>
          </div>
        ) : found.status === "error" ? (
          <div className="flex h-full flex-col items-center justify-center gap-2 p-6 text-center" role="alert" data-library-state="error">
            <Icon name="AlertTriangle" size={24} className="text-muted-foreground/60" />
            <p className="text-sm font-medium text-foreground">The file did not load</p>
            <Button variant="secondary" size="sm" icon="RefreshCw" onClick={() => setAttempt((n) => n + 1)}>Try again</Button>
          </div>
        ) : row ? (
          <>
            {fromChatLabel(row) ? (
              <p className="sr-only">{fromChatLabel(row)}</p>
            ) : null}
            <ArtifactViewerModal
              sessionId=""
              entry={viewerEntry(row)}
              downloadUrl={contentUrl(row.id)}
              readOnly
              onClose={() => router.push("/artifacts")}
            />
          </>
        ) : null}
      </div>
    </div>
  );
}
