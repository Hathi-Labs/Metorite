"use client";

/**
 * The app Team chats (TC-4, `project-docs/specs/team_chats.md` §7.5 and §8).
 *
 * The groups at the left, and one group at the right. On a phone it is the
 * list, or the group on its own. The page opens on messages, and everything
 * that changes a group is in its menu, for an admin.
 *
 * The server decides who reads what. The page shows its answer. It reads the
 * list again each minute while it shows, and when its tab comes back
 * (`lib/listPoll.ts`). So a group that a person may not read any more leaves
 * an idle screen within a minute, and an active one at its next read. Its
 * messages live in `MessageThread`, which unmounts.
 */

import { useParams, useRouter, useSearchParams } from "next/navigation";
import { useCallback, useEffect, useRef, useState } from "react";

import { useAccess } from "@/components/AccessProvider";
import { AppTopBar } from "@/components/AppTopBar";
import { EmptyState } from "@/components/EmptyState";
import Button from "@/components/ui/Button";
import { SkeletonRows } from "@/components/ui/Skeleton";
import { useToast } from "@/components/ui/Toast";
import { useViewMode } from "@/components/ViewModeProvider";
import { invalidate, peek, put } from "@/lib/dataCache";
import { openAssistant } from "@/lib/shell/assistant";
import { ShellJob } from "@/lib/shell/doJob";
import { fetchDirectory } from "@/lib/rooms";
import { isStandalone } from "@/lib/shell/installPrompt";
import { dropSharedFile, readyForShare, shareTargetOn, takeSharedFile } from "@/lib/sharedFile";
import { useCachedResource } from "@/lib/useCachedResource";

import {
  LIST_KEY,
  asTeamChatError,
  listTeamChats,
  newestFirst,
  readWhatsApp,
  type ChatList,
  type TeamChat,
  type WaStatus,
} from "../lib/api";
import { briefDay, showsBrief } from "../lib/brief";
import { entryLabel, entryShows } from "../lib/connect";
import { groupOfFile } from "../lib/dialog";
import { startListPoll } from "../lib/listPoll";
import { errorWords, type Person } from "../lib/words";
import { useLate } from "../lib/useLate";
import AnswersDialog from "./AnswersDialog";
import DailyBrief from "./DailyBrief";
import FileDialog from "./FileDialog";
import { KeepDialog, PeopleDialog, RemoveDialog, RenameDialog } from "./GroupDialogs";
import GroupList from "./GroupList";
import type { GroupAct } from "./GroupMenu";
import GroupPane, { NoGroup, groupHref } from "./GroupPane";
import WhatsAppDialog from "./WhatsAppDialog";

/**
 * The start text of the job "Ask about a group". It waits in the composer as a
 * draft, so the member reads it and sends it. It names no group of the member.
 */
export const ASK_ABOUT_GROUP = "What happened in my team chats this week?";

/** One sentence that says what Team chats is. */
const WHAT_IT_IS =
  "Team chats keeps the messages of your work groups, so that you can read and search them here.";

type Dialog =
  | { act: "add"; shared?: File | null }
  | { act: "whatsapp" }
  | { act: GroupAct; chat: TeamChat; shared?: File };

/**
 * A file from the Android share sheet (TC-L7, `team_chats.md` §7.14). The
 * address holds `shared`, and `onFile` gets the file once, or null when it did
 * not arrive. A member who is no admin gets `onRefused`, and the file goes.
 *
 * Only the installed app takes a file. The share sheet opens that app, and a
 * form on another site opens a tab, so such a form cannot fill the dialog.
 */
function useSharedFile(o: {
  shared: string | null;
  /** The list answered. */
  ready: boolean;
  canManage: boolean;
  onFile: (file: File | null) => void;
  onRefused: () => void;
}) {
  const { shared, ready, canManage, onFile, onRefused } = o;
  // An admin opened the page in the installed app, so the next share stays here.
  useEffect(() => {
    if (canManage && isStandalone(window as never)) void readyForShare();
    else if (!shareTargetOn()) void readyForShare();
  }, [canManage]);
  const taken = useRef(false);
  // Nobody waits for a file when the page opens with no `shared`, so one that is
  // left goes. Once only: a later share must not meet a delete of this page.
  const opened = useRef(false);
  useEffect(() => {
    if (opened.current) return;
    opened.current = true;
    if (shared === null) dropSharedFile();
  }, [shared]);
  useEffect(() => {
    if (!shareTargetOn()) return;
    if (shared === null) {
      taken.current = false;
      return;
    }
    if (!ready || taken.current) return;
    taken.current = true;
    if (canManage && isStandalone(window as never)) void takeSharedFile().then(onFile);
    else if (canManage) {
      dropSharedFile();
      onFile(null);
    }
    else {
      dropSharedFile();
      onRefused();
    }
  }, [shared, ready, canManage, onFile, onRefused]);
}

/**
 * Connect WhatsApp, for an admin (TC-WA-3, `team_chats.md` §7.12.6). The
 * entry shows only when the first read answers: the flag is on, and the
 * member is an admin. A 404 or a 403 draws nothing.
 */
function useWhatsApp(wanted: boolean): {
  shows: boolean;
  status: WaStatus | null;
  setStatus: (status: WaStatus) => void;
} {
  const [found, setFound] = useState<{ shows: boolean; status: WaStatus | null }>({
    shows: false,
    status: null,
  });
  useEffect(() => {
    if (!wanted) return;
    const stop = new AbortController();
    readWhatsApp(stop.signal).then(
      (status) => setFound({ shows: true, status }),
      (err) => {
        const error = asTeamChatError(err);
        if (!stop.signal.aborted) setFound({ shows: entryShows(error.code), status: null });
      },
    );
    return () => stop.abort();
  }, [wanted]);
  const setStatus = useCallback((status: WaStatus) => setFound({ shows: true, status }), []);
  return { shows: wanted && found.shows, status: found.status, setStatus };
}

/** My email and my name. The name comes from the directory, for an admin only. */
function useMe(email: string, wanted: boolean): Person {
  const [me, setMe] = useState<Person>({ email, name: "" });
  useEffect(() => {
    if (!email || !wanted) return;
    let live = true;
    fetchDirectory(email).then(
      (found) => {
        const mine = found.find((d) => d.subject.toLowerCase() === email.toLowerCase());
        if (live) setMe({ email, name: mine?.displayName ?? "" });
      },
      () => {
        // The left half of the email is my name then (`personDisplayName`).
      },
    );
    return () => {
      live = false;
    };
  }, [email, wanted]);
  return me.email === email ? me : { email, name: "" };
}

/** Put a group in the list on the screen, before the list reads again. */
function showChat(chat: TeamChat): void {
  const now = peek<ChatList>(LIST_KEY)?.data;
  if (!now?.on) return;
  const others = now.chats.filter((c) => c.id !== chat.id);
  put<ChatList>(LIST_KEY, { ...now, chats: newestFirst([...others, chat]) });
}

export default function TeamChats() {
  const params = useParams<{ chatId?: string }>();
  const query = useSearchParams();
  const messageId = query.get("message");
  // A link to a message always opens the messages.
  const happened = messageId === null && query.get("view") === "happened";
  const inFiles = messageId === null && query.get("view") === "files";
  const router = useRouter();
  const toast = useToast();
  const { isMobile } = useViewMode();
  const { access } = useAccess();
  const list = useCachedResource<ChatList>(LIST_KEY, listTeamChats);
  const readList = list.refresh;
  useEffect(
    () =>
      startListPoll({
        doc: document,
        read: readList,
        setIntervalFn: (fn, ms) => window.setInterval(fn, ms),
        clearIntervalFn: (handle) => window.clearInterval(handle as number),
      }),
    [readList],
  );
  const canManage = list.data?.on === true && list.data.canManage;
  const filesOn = list.data?.on === true && list.data.filesOn;
  const me = useMe(access.email, canManage);
  const whatsapp = useWhatsApp(canManage);
  const late = useLate(list.loading);

  const [dialog, setDialog] = useState<Dialog | null>(null);
  /** The group that the server closed to me while I read it. */
  const [goneId, setGoneId] = useState<string | null>(null);
  /**
   * The group that the page opened on, with no group in the address. It stays,
   * so a list that reads again never takes the messages from under the eye.
   */
  const [firstId, setFirstId] = useState<string | null>(null);
  /** The groups that I removed. They leave the screen before the list reads again. */
  const [removed, setRemoved] = useState<ReadonlySet<string>>(new Set());
  /** A new number opens the group again at its newest message. */
  const [opened, setOpened] = useState(0);

  const routeId = params.chatId ?? null;
  const [seenRoute, setSeenRoute] = useState(routeId);
  if (seenRoute !== routeId) {
    setSeenRoute(routeId);
    setGoneId(null);
    setFirstId(null);
  }
  const chats = list.data?.on ? list.data.chats.filter((c) => !removed.has(c.id)) : [];
  // On a desktop the page opens on messages: the newest group that I read.
  const newest = chats.find((c) => c.can_read)?.id ?? null;
  if (firstId === null && newest !== null) setFirstId(newest);
  const openId = routeId ?? (isMobile ? null : (firstId ?? newest));
  const open = openId === goneId ? undefined : chats.find((c) => c.id === openId);

  /**
   * The list was read, and it does not hold this group. A later read of the
   * list then keeps the words on the screen, and never a blank.
   */
  const [missingId, setMissingId] = useState<string | null>(null);
  if (list.data && !list.refreshing && !open && openId !== missingId) setMissingId(openId);

  const onGone = () => {
    setGoneId(openId);
    invalidate(LIST_KEY);
  };
  useSharedFile({
    shared: query.get("shared"),
    ready: list.data !== null && list.data !== undefined,
    canManage,
    onFile: (file) => {
      const chat = file ? groupOfFile(chats, file.name) : null;
      setDialog(file && chat ? { act: "file", chat, shared: file } : { act: "add", shared: file });
      router.replace("/team-chats", { scroll: false });
    },
    onRefused: () => {
      // With Team chats off, the page itself says why.
      if (list.data?.on) toast.show({ key: "team-chats:shared", variant: "error", title: errorWords("not_allowed") });
      router.replace("/team-chats", { scroll: false });
    },
  });
  const act = (kind: GroupAct, chat: TeamChat) => setDialog({ act: kind, chat });
  const close = () => setDialog(null);
  const saved = (chat: TeamChat, said: string) => {
    setGoneId(null);
    showChat(chat);
    toast.show({ key: `team-chat:${chat.id}`, variant: "success", title: said });
  };

  // Below the sm width the WhatsApp entry shows its icon only, so the title
  // "Team chats" reads in full at 390 px. The name stays in aria-label and title.
  const waLabel = entryLabel(whatsapp.status?.state ?? null);
  const addButton = canManage ? (
    <div className="flex items-center gap-2">
      {whatsapp.shows ? (
        <Button
          variant="secondary"
          size="sm"
          icon="MessageCircle"
          aria-label={waLabel}
          title={waLabel}
          onClick={() => setDialog({ act: "whatsapp" })}
        >
          <span className="hidden sm:inline">{waLabel}</span>
        </Button>
      ) : null}
      <Button variant="secondary" size="sm" icon="Plus" onClick={() => setDialog({ act: "add" })}>
        Add a group
      </Button>
    </div>
  ) : null;

  // ── What the body shows ──────────────────────────────────────────────────
  let body: React.ReactNode;
  if (!list.data) {
    body = list.error ? (
      <div role="alert" className="flex flex-1 flex-col items-center justify-center gap-3 p-8 text-center">
        <p className="max-w-sm text-sm text-muted-foreground">{list.error}</p>
        <Button variant="secondary" size="sm" loading={list.refreshing} onClick={list.refresh}>
          Try again
        </Button>
      </div>
    ) : (
      <div className="flex min-h-0 flex-1" aria-busy="true">
        <div className={`p-4 ${isMobile ? "w-full" : "w-72 shrink-0 border-r border-border"}`}>
          {late ? <SkeletonRows count={4} label="Loading the groups" /> : null}
        </div>
      </div>
    );
  } else if (!list.data.on) {
    body = (
      <EmptyState
        icon={list.data.code === "off" ? "MessagesSquare" : "Lock"}
        message={list.data.words}
        hint={list.data.code === "off" ? "When it is on, you read your work groups here." : undefined}
      />
    );
  } else if (chats.length === 0 && !routeId) {
    body = (
      <EmptyState
        icon="MessagesSquare"
        message={WHAT_IT_IS}
        hint={canManage ? undefined : "Ask an admin to add you to a group."}
        action={
          canManage
            ? { label: "Add a group", icon: "Plus", onClick: () => setDialog({ act: "add" }) }
            : undefined
        }
      />
    );
  } else {
    const pane = open ? (
      <GroupPane
        key={`${open.id}:${opened}`}
        chat={open}
        me={access.email}
        isMobile={isMobile}
        messageId={routeId ? messageId : null}
        view={routeId === null ? "messages" : happened ? "happened" : inFiles ? "files" : "messages"}
        filesOn={filesOn}
        onAct={canManage ? (kind) => act(kind, open) : undefined}
        onGone={onGone}
      />
    ) : openId === null ? (
      <EmptyState icon="MessagesSquare" message="Choose a group to read." />
    ) : list.refreshing && openId !== goneId && openId !== missingId ? (
      <div className="flex-1" aria-busy="true" />
    ) : (
      <NoGroup isMobile={isMobile} />
    );
    if (isMobile && routeId) body = pane;
    else {
      body = (
        <div className="flex min-h-0 flex-1">
          <nav
            aria-label="Groups"
            className={`min-h-0 overflow-y-auto ${isMobile ? "w-full" : "w-72 shrink-0 border-r border-border"}`}
          >
            <GroupList chats={chats} openId={isMobile ? null : openId} />
          </nav>
          {isMobile ? null : pane}
        </div>
      );
    }
  }

  // The group on a phone draws its own bar, with the way back.
  const ownBar = isMobile && routeId !== null && list.data?.on === true;

  return (
    <div className="flex h-full min-h-0 flex-col">
      {ownBar ? null : <AppTopBar title="Team chats" actions={addButton} />}
      {list.data?.on === true && routeId === null && showsBrief(chats) ? (
        // A new link, such as a tap on the morning push, starts the brief again.
        <DailyBrief key={query.get("brief") ?? ""} first={briefDay(query.get("brief"))} />
      ) : null}
      {body}
      {/* The shell jobs (`team_chats.md` §8). "Add a group" opens no form for a member who cannot manage. */}
      <ShellJob id="add-group" ready={!list.loading} onOpen={() => canManage && setDialog({ act: "add" })} />
      <ShellJob id="ask-group" onOpen={() => openAssistant({ draft: ASK_ABOUT_GROUP })} />

      {dialog?.act === "add" || dialog?.act === "file" ? (
        <FileDialog
          chat={dialog.act === "file" ? dialog.chat : null}
          me={me}
          filesOn={filesOn}
          shared={dialog.shared}
          onClose={close}
          onSaved={(added, isNew) => {
            if (added) showChat(added);
            else invalidate(LIST_KEY);
            if (dialog.act === "file" && isNew) setOpened((n) => n + 1);
          }}
          onFilesIn={() => setOpened((n) => n + 1)}
          onOpen={(id) => router.push(groupHref(id), { scroll: false })}
        />
      ) : null}
      {dialog?.act === "whatsapp" ? (
        <WhatsAppDialog
          me={me}
          filesOn={filesOn}
          chats={chats}
          first={whatsapp.status}
          onClose={close}
          onStatus={whatsapp.setStatus}
          onLinked={(chat, title) => {
            showChat(chat);
            toast.show({ key: `team-chat:${chat.id}`, variant: "success", title: `Linked ${title}` });
          }}
        />
      ) : null}
      {dialog?.act === "rename" ? <RenameDialog chat={dialog.chat} onClose={close} onSaved={saved} /> : null}
      {dialog?.act === "people" ? (
        <PeopleDialog chat={dialog.chat} me={access.email} onClose={close} onSaved={saved} />
      ) : null}
      {dialog?.act === "answers" ? (
        <AnswersDialog
          chat={dialog.chat}
          me={me}
          onClose={() => {
            close();
            // A match or a save changes what the list says about Mira.
            invalidate(LIST_KEY);
          }}
          onSaved={(said) => toast.show({ key: `team-chat:${dialog.chat.id}`, variant: "success", title: said })}
        />
      ) : null}
      {dialog?.act === "keep" ? <KeepDialog chat={dialog.chat} onClose={close} onSaved={saved} /> : null}
      {dialog?.act === "remove" ? (
        <RemoveDialog
          chat={dialog.chat}
          onClose={close}
          onRemoved={() => {
            const { chat } = dialog;
            close();
            setFirstId(null);
            setRemoved((ids) => new Set([...ids, chat.id]));
            toast.show({ key: `team-chat:${chat.id}`, variant: "success", title: `Removed ${chat.title}` });
            invalidate(LIST_KEY);
            router.replace("/team-chats", { scroll: false });
          }}
        />
      ) : null}
    </div>
  );
}
