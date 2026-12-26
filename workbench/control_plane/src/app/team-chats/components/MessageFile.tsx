"use client";

/**
 * The file of one message (FILES-4a, `team_chats.md` §7.15.8): a photo in a
 * box that never changes its size, or a row that opens or saves the file.
 *
 * The bytes come from the one `FileLoader` of the group. No picture has the
 * address of the route: an `<img>` cannot show a refusal, and it cannot wait
 * for its turn.
 */

import { useCallback, useEffect, useRef, useState, useSyncExternalStore, type RefObject } from "react";

import Icon from "@/components/Icon";
import { ImageStage } from "@/components/ImageStage";
import Button from "@/components/ui/Button";
import Modal from "@/components/ui/Modal";
import { Skeleton } from "@/components/ui/Skeleton";
import { saveBlob } from "@/lib/export";

import { asTeamChatError, fileHref, isAbort, type ChatFile } from "../lib/api";
import { fileView, fileWords, fromLine, saveName, type FileLoader, type FileOf } from "../lib/files";

/** What each file of a list of messages or files shares. */
export interface FileWorld {
  chatId: string;
  loader: FileLoader;
  /** The box that scrolls. A photo loads when it comes near its edge. */
  root: RefObject<HTMLElement | null>;
  /** False while another tab or the results stand over the messages. */
  shown: boolean;
}

interface Props {
  world: FileWorld;
  message: FileOf;
  file: ChatFile;
  /** In the grid of the tab "Files" the box fills its place. */
  fill?: boolean;
}

/** A photo starts to load at this distance from the screen. */
const NEAR = "300px 0px";

export default function MessageFile(props: Props) {
  const view = fileView(props.message, props.file);
  if (view.how === "lost") {
    return (
      <span className="inline-flex max-w-full items-center gap-1.5 text-xs text-muted-foreground">
        <Icon name="CircleAlert" size={14} className="shrink-0" aria-hidden />
        <span className="min-w-0 italic [overflow-wrap:anywhere]">
          {view.name ? `${view.name}: ` : ""}
          {view.words}
        </span>
      </span>
    );
  }
  return view.how === "picture" ? <Photo {...props} name={view.name} size={view.size} /> : <Row {...props} view={view} />;
}

/** Save the file under its name. It gives our words when the file did not come. */
function useSave({ world, message, file }: Props) {
  const [busy, setBusy] = useState(false);
  const [words, setWords] = useState<string | null>(null);
  const save = useCallback(async () => {
    setBusy(true);
    setWords(null);
    try {
      saveBlob(await world.loader.take(file.id), saveName(message, file));
    } catch (err) {
      if (!isAbort(err)) setWords(fileWords(asTeamChatError(err).code));
    } finally {
      setBusy(false);
    }
  }, [world.loader, message, file]);
  return { busy, words, save };
}

function Row({ view, ...props }: Props & { view: Exclude<ReturnType<typeof fileView>, { how: "lost" }> }) {
  const { busy, words, save } = useSave(props);
  const text = (
    // The icon stands here and not in the Button, where a long name squeezes it.
    <span className="flex min-w-0 items-center gap-2">
      <Icon name={view.icon} size={14} className="shrink-0" aria-hidden />
      <span className="min-w-0 truncate">{view.name}</span>
      {view.size ? <span className="shrink-0 text-xs font-normal text-muted-foreground">{view.size}</span> : null}
    </span>
  );
  return (
    <span className="flex max-w-full flex-col items-start gap-1">
      {view.how === "tab" ? (
        <Button
          variant="secondary"
          size="sm"
          className="max-w-full"
          href={fileHref(props.world.chatId, props.file.id)}
          target="_blank"
          rel="noopener noreferrer"
          aria-label={`Open ${view.name} in a new tab`}
          title={view.name}
        >
          {text}
        </Button>
      ) : (
        <Button
          variant="secondary"
          size="sm"
          className="max-w-full"
          loading={busy}
          aria-label={`Download ${view.name}`}
          title={view.name}
          onClick={() => void save()}
        >
          {text}
        </Button>
      )}
      {words ? (
        <span role="alert" className="text-xs text-destructive">
          {words}
        </span>
      ) : null}
    </span>
  );
}

function Photo({ name, size, ...props }: Props & { name: string; size: string | null }) {
  const { world, message, file, fill } = props;
  const { loader, root, shown } = world;
  const box = useRef<HTMLDivElement>(null);
  const [large, setLarge] = useState(false);
  /** The person pressed "Show", so the focus and the words follow this photo. */
  const [asked, setAsked] = useState(false);
  const wantsFocus = useRef(false);
  const { busy, words, save } = useSave(props);
  const state = useSyncExternalStore(
    useCallback((tell: () => void) => loader.subscribe(file.id, tell), [loader, file.id]),
    () => loader.state(file.id),
    () => loader.state(file.id),
  );

  // The dialog stands over the page, so another tab must close it.
  if (large && !shown) setLarge(false);

  useEffect(() => {
    if (!wantsFocus.current || state.is !== "shown") return;
    wantsFocus.current = false;
    // "Show" went with its focus. Give it to the photo, if nobody took it.
    if (document.activeElement === document.body) box.current?.querySelector("button")?.focus({ preventScroll: true });
  }, [state.is]);

  useEffect(() => {
    const el = box.current;
    if (!el || !shown) return;
    const eye = new IntersectionObserver(
      (entries) => {
        if (entries.at(-1)!.isIntersecting) loader.comesNear(file.id, file.size);
        else loader.goesAway(file.id);
      },
      { root: root.current, rootMargin: NEAR },
    );
    eye.observe(el);
    return () => {
      eye.disconnect();
      loader.goesAway(file.id);
    };
  }, [loader, root, shown, file.id, file.size]);

  const from = fromLine(message);
  return (
    // One size in each state, so the thread never moves when a photo arrives.
    <div
      ref={box}
      data-photo={state.is}
      className={`relative overflow-hidden rounded-md ${fill ? "aspect-square w-full bg-muted" : "size-60 max-w-full"}`}
    >
      {state.is === "shown" ? (
        <Button
          variant="ghost"
          size="none"
          className="size-full overflow-hidden rounded-md"
          aria-label={`Open the photo from ${from}`}
          onClick={() => setLarge(true)}
        >
          {/* eslint-disable-next-line @next/next/no-img-element */}
          <img src={state.url} alt="" draggable={false} className="size-full object-contain" />
        </Button>
      ) : state.is === "ask" || (asked && state.is === "loading") ? (
        <div className="flex size-full flex-col items-center justify-center gap-2 rounded-md border border-border p-3 text-center text-xs text-muted-foreground">
          <Icon name="Image" size={20} aria-hidden />
          {state.is === "ask" && state.words ? <span role={asked ? "alert" : "status"}>{state.words}</span> : null}
          {/* The same button while the photo loads, so the focus stays on it. */}
          <Button
            variant="secondary"
            size="sm"
            aria-busy={state.is === "loading"}
            aria-label={`${state.is === "loading" ? "Loading" : "Show"} the photo from ${from}`}
            onClick={() => {
              setAsked(true);
              wantsFocus.current = true;
              loader.show(file.id);
            }}
          >
            {state.is === "loading" ? "Loading" : size ? `Show, ${size}` : "Show"}
          </Button>
        </div>
      ) : state.is === "gone" ? (
        <div className="flex size-full flex-col items-center justify-center gap-2 rounded-md border border-border p-3 text-center text-xs text-muted-foreground">
          <Icon name="Image" size={20} aria-hidden />
          <span role={asked ? "alert" : undefined}>{state.words}</span>
        </div>
      ) : (
        <Skeleton className="size-full" />
      )}
      {large && state.is === "shown" ? (
        <Modal
          open
          onClose={() => setLarge(false)}
          title={name}
          icon="Image"
          size="6xl"
          description={from}
          className="h-[92dvh] max-h-[92dvh] max-w-[96vw]! max-sm:h-full max-sm:max-h-full max-sm:max-w-full!"
        >
          <ImageStage
            file={{ attachment_id: file.id, name: name === "Photo" ? `The photo from ${from}` : name, url: state.url }}
            prev={null}
            next={null}
          />
          <div className="flex shrink-0 items-center justify-end gap-3 border-t border-border px-4 py-2">
            {words ? (
              <span role="alert" className="min-w-0 flex-1 text-xs text-destructive">
                {words}
              </span>
            ) : null}
            <Button variant="secondary" size="sm" icon="Download" loading={busy} onClick={() => void save()}>
              Download
            </Button>
          </div>
        </Modal>
      ) : null}
    </div>
  );
}
