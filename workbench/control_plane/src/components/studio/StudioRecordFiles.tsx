"use client";

/**
 * The files of one field of a record (task 6781): the name of each file, a small picture of an image, and a link
 * that saves the file. The link goes to the serve route (`door.fileUrl`), which checks the member again.
 *
 * The names come from the read of the record (`RowsMeta.files`). The server names only a file that the member may
 * open. So a file with no name gets no link, and it reads "File attached". No id shows.
 */
import { useEffect, useRef, useState } from "react";

import Icon from "@/components/Icon";
import type { ShownFiles, StudioDataDoor } from "@/lib/studio/dataDoor";
import { fileIds } from "@/lib/studio/blocks";
import { fileWords } from "@/lib/studio/formFile";
import { PICTURE_RETRY_MS, pictureTurns } from "@/lib/studio/pictureQueue";

/** The types that a browser draws from the serve route. */
const PICTURE = new Set(["image/png", "image/jpeg"]);

export interface StudioRecordFilesProps {
  door: StudioDataDoor;
  object: string;
  record: string;
  field: string;
  label: string;
  value: unknown;
  files?: ShownFiles;
}

const BOX = "flex h-14 w-14 shrink-0 items-center justify-center overflow-hidden rounded border border-border";

/**
 * A small picture. It loads when it is on the screen and has its turn (`pictureQueue.ts`), and a picture that did not
 * come tries again. An icon holds the place before that, and for a picture that never comes.
 */
function Picture({ src }: { src: string }) {
  const box = useRef<HTMLSpanElement | null>(null);
  const [near, setNear] = useState(false);
  const [tries, setTries] = useState(0);
  const [turn, setTurn] = useState(false);
  const back = useRef<(() => void) | null>(null);
  useEffect(() => {
    const el = box.current;
    if (!el || near) return;
    const watch = new IntersectionObserver((hits) => { if (hits.some((h) => h.isIntersecting)) setNear(true); });
    watch.observe(el);
    return () => watch.disconnect();
  }, [near]);
  useEffect(() => {
    if (!near || tries > PICTURE_RETRY_MS.length) return;
    const start = () => { back.current = pictureTurns.take(() => setTurn(true)); };
    const wait = tries === 0 ? 0 : PICTURE_RETRY_MS[tries - 1];
    const timer = setTimeout(start, wait);
    return () => {
      clearTimeout(timer);
      back.current?.();
      back.current = null;
    };
  }, [near, tries]);
  const failed = () => {
    setTurn(false);
    setTries((n) => n + 1);
  };
  return (
    <span ref={box} className={BOX}>
      {turn ? <img src={src} alt="" width={56} height={56} className="h-14 w-14 object-cover" onLoad={() => back.current?.()} onError={failed} />
        : <Icon name="Image" size={16} className="text-muted-foreground" />}
    </span>
  );
}

export default function StudioRecordFiles({ door, object, record, field, label, value, files }: StudioRecordFilesProps) {
  const ids = fileIds(value);
  const names = Object.fromEntries(Object.entries(files ?? {}).map(([id, f]) => [id, f.name]));
  return (
    <ul aria-label={`Files of ${label}`} className="mt-1 space-y-2">
      {ids.map((id, i) => {
        const known = files && Object.hasOwn(files, id) ? files[id] : undefined;
        const name = fileWords(ids, i, names);
        const href = known && door.fileUrl ? door.fileUrl({ object, record, field, id }) : null;
        return (
          <li key={id} className="flex min-w-0 items-center gap-2 text-xs text-foreground">
            {href && known && PICTURE.has(known.mime) ? <Picture src={href} />
              : <Icon name={known ? "FileText" : "Paperclip"} size={16} className="shrink-0 text-muted-foreground" />}
            {href ? (
              <a href={href} download={name} aria-label={`Download ${name}`}
                className="min-w-0 break-words text-primary hover:underline">{name}</a>
            ) : <span className="min-w-0 break-words">{name}</span>}
          </li>
        );
      })}
    </ul>
  );
}
