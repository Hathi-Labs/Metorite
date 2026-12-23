"use client";

/**
 * Projects · the Share button of the project header (WS-64 PJM-2, D-OP-18).
 *
 * The faces of the members and the word Share. It opens `MembersDialog`. The
 * page draws it only when `canShare` says so: the organization has project
 * members, and the project is not personal.
 */

import { PersonAvatar } from "@/components/room/Identity";
import Button from "@/components/ui/Button";

import { type MembersRead, memberName, shareFaces, shareLabel } from "../lib/projectMembers";

export function ShareButton({
  read,
  compact,
  onOpen,
}: {
  read: MembersRead;
  /** The narrow header: the word goes when the row is short. */
  compact: boolean;
  onOpen: () => void;
}) {
  const faces = shareFaces(read.rows ?? []);
  const label = shareLabel(read);
  return (
    <Button
      className="shrink-0"
      variant="ghost"
      size="sm"
      icon={faces.length ? undefined : "Users"}
      aria-label={label}
      title={label}
      data-share-project=""
      onClick={onOpen}
    >
      {faces.length ? (
        <span className="flex items-center" aria-hidden>
          {faces.map((m, i) => (
            // The face has a tint and no fill, so the page colour goes below it.
            <span
              key={m.subject}
              className={`inline-flex rounded-full bg-background ring-2 ring-background ${i === 0 ? "" : "-ml-1"}`}
            >
              <PersonAvatar email={m.subject} displayName={memberName(m)} size={18} />
            </span>
          ))}
        </span>
      ) : null}
      <span className={compact ? "hidden @[40rem]:inline" : ""}>Share</span>
    </Button>
  );
}

export default ShareButton;
