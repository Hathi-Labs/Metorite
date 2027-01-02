import type { ArtifactAttachmentRef, SendAttachment } from "../lib/api";
import { DRAFT_HAS_FILES, listedFileNames, storedFilesToTell, type StoredFiles } from "../lib/draftAutosave";
import { visibleFileName } from "../lib/forward";
import type { EmailAccount } from "../lib/types";

/**
 * The line of a composer about the stored files of its draft (task 7413).
 * The DraftCard, the inline reply and the full composer draw it above Send.
 * `storedFilesToTell` is the one rule. Fence: `draftFilesOnce.test.ts`.
 */
export function DraftFilesNote({
  draft, provider, hadFile, attachments, artifacts, className = "",
}: {
  draft: StoredFiles | null;
  provider: EmailAccount["provider"] | undefined;
  hadFile: boolean | null;
  attachments: readonly SendAttachment[];
  artifacts: readonly ArtifactAttachmentRef[];
  className?: string;
}) {
  const names = storedFilesToTell(draft, provider, hadFile, listedFileNames(attachments, artifacts));
  if (!names) return null;
  return (
    <p data-draft-has-files="" className={`break-words text-[11px] leading-snug text-muted-foreground ${className}`}>
      {DRAFT_HAS_FILES}
      {names.map((name, i) => (
        <span key={i}>{i === 0 ? " Files: " : ", "}<bdi>{visibleFileName(name)}</bdi></span>
      ))}
    </p>
  );
}
