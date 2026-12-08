"use client";

/**
 * The "Build an app" dialog (STORE-2, task 5573, `ai_studio.md` §6.8).
 *
 * The interaction. A member presses "Build an app" in the app store or on
 * `/studio`. This dialog shows three paths. "Describe it" goes to the build
 * bar of `/studio`, and the bar takes the focus. "Set up" shows the kit
 * download and the Claude Code setup. "Choose a .zip" reads an app folder in
 * the browser, checks it on the server, and lists each problem with its file
 * and line. "Save as a draft" makes the private draft and opens it.
 *
 * Each rule lives in a pure module: `buildAppEntry.ts` (who sees what) and
 * `folderUpload.ts` (the read, the check, the save and the words). This file
 * draws what they decide. It uses the shared `Modal`, `Button` and `Input`.
 */
import { useRouter } from "next/navigation";
import { useEffect, useMemo, useRef, useState, type ReactNode } from "react";

import { useAccess } from "@/components/AccessProvider";
import Icon from "@/components/Icon";
import Button from "@/components/ui/Button";
import { Input } from "@/components/ui/Input";
import Modal from "@/components/ui/Modal";
import { useToast } from "@/components/ui/Toast";
import { agentClients } from "@/app/integrations/lib/agents";
import { buildHref } from "./packageDraft";
import { AGENT_TOOLS_LINE, BUILD_WORDS, buildBarHref, type BuildPaths } from "./buildAppEntry";
import {
  CHECK_WORDS,
  FolderRefusal,
  MAX_APP_NAME,
  UPLOAD_WORDS,
  afterSave,
  canSaveFolder,
  checkFolder,
  checkView,
  createFromFolder,
  onceSave,
  problemLine,
  readAppFolder,
  type AppFolder,
  type FolderCheck,
  type UploadRefusal,
  type UploadState,
} from "./folderUpload";
import { OUTSIDE_KIT_HREF, OUTSIDE_KIT_LABEL, OUTSIDE_KIT_TITLE, outsideKitFileName } from "./outsideKit/download";

/** The address of the full agent setup, in Integrations (EA-4b). */
export const AGENT_SETUP_HREF = "/integrations?view=agents";

type Step = "choose" | "agent" | "upload";

export type { UploadState };

/**
 * The body of "Build an app": the three paths and the step of each. The store
 * draws it in its own dialog, in place of its sections, so no dialog opens over
 * another. `/studio` draws it in `BuildAppDialog`.
 */
export function BuildAppPanel({
  paths,
  onLeave,
  onUploadOff,
  onExit,
  focusOnMount = false,
}: {
  paths: BuildPaths;
  /** A path opens another page. The caller closes its dialog, then the panel goes. */
  onLeave: () => void;
  /** The server answered 404 for the upload: the organization does not have it. */
  onUploadOff: () => void;
  /** Leave the panel for the dialog that holds it (the store). */
  onExit?: () => void;
  /** Put the focus on the first path. The button that opened the panel is gone. */
  focusOnMount?: boolean;
}) {
  const router = useRouter();
  const [step, setStep] = useState<Step>("choose");
  const box = useRef<HTMLDivElement | null>(null);
  const onGo = (href: string) => {
    onLeave();
    router.push(href);
  };
  useEffect(() => {
    if (focusOnMount) box.current?.querySelector<HTMLButtonElement>("button")?.focus();
  }, [focusOnMount]);
  return (
    <div ref={box} className="flex flex-col gap-4" data-build-app="" data-build-step={step}>
      {step === "choose" && onExit && (
        <div>
          <Button variant="ghost" size="sm" icon="ArrowLeft" onClick={onExit}>{BUILD_WORDS.backToStore}</Button>
        </div>
      )}
      {step === "choose" && (
        <ChoosePath
          paths={paths}
          onDescribe={() => onGo(buildBarHref())}
          onAgent={() => setStep("agent")}
          onUpload={() => setStep("upload")}
        />
      )}
      {step === "agent" && <AgentPath onBack={() => setStep("choose")} />}
      {step === "upload" && (
        <UploadPath onBack={() => setStep("choose")} onOpen={(id) => onGo(buildHref(id))} onOff={onUploadOff} />
      )}
    </div>
  );
}

/** "Build an app" as a dialog of its own, for `/studio`. */
export default function BuildAppDialog({
  open,
  onClose,
  paths,
  onUploadOff,
}: {
  open: boolean;
  onClose: () => void;
  paths: BuildPaths;
  onUploadOff: () => void;
}) {
  const [leaving, setLeaving] = useState(false);
  const leave = () => {
    setLeaving(true);
    onClose();
  };
  return (
    <Modal
      open={open}
      onClose={() => {
        setLeaving(false);
        onClose();
      }}
      title={BUILD_WORDS.title}
      description={BUILD_WORDS.description}
      icon="Hammer"
      size="xl"
      placement="top"
      // A path that opens a page hands the focus on (path a gives it to the bar), so the dialog gives none back.
      finalFocus={leaving ? false : undefined}
    >
      <div className="max-h-[75vh] overflow-y-auto p-4">
        <BuildAppPanel paths={paths} onLeave={leave} onUploadOff={onUploadOff} />
      </div>
    </Modal>
  );
}

function PathRow({ icon, title, line, action, onClick, id }: {
  icon: string; title: string; line: string; action: string; onClick: () => void; id: string;
}) {
  return (
    <li data-build-path={id} className="flex flex-wrap items-center gap-3 rounded-lg border border-border px-3 py-2.5">
      <span className="flex h-8 w-8 shrink-0 items-center justify-center rounded-lg bg-secondary text-muted-foreground">
        <Icon name={icon} size={16} />
      </span>
      <span className="flex min-w-0 flex-1 flex-col gap-0.5">
        <span className="break-words text-sm font-medium text-foreground">{title}</span>
        <span className="break-words text-xs leading-snug text-muted-foreground">{line}</span>
      </span>
      <Button variant="secondary" size="sm" onClick={onClick} aria-label={`${action}: ${title}`}>
        {action}
      </Button>
    </li>
  );
}

export function ChoosePath({ paths, onDescribe, onAgent, onUpload }: {
  paths: BuildPaths; onDescribe: () => void; onAgent: () => void; onUpload: () => void;
}) {
  return (
    <ul className="flex flex-col gap-2">
      {paths.describe && (
        <PathRow id="describe" icon="Sparkles" title={BUILD_WORDS.describeTitle} line={BUILD_WORDS.describeLine}
          action={BUILD_WORDS.describeAction} onClick={onDescribe} />
      )}
      {paths.agent && (
        <PathRow id="agent" icon="Terminal" title={BUILD_WORDS.agentTitle} line={BUILD_WORDS.agentLine}
          action={BUILD_WORDS.agentAction} onClick={onAgent} />
      )}
      {paths.upload && (
        <PathRow id="upload" icon="FolderUp" title={BUILD_WORDS.uploadTitle} line={BUILD_WORDS.uploadLine}
          action={BUILD_WORDS.uploadAction} onClick={onUpload} />
      )}
    </ul>
  );
}

function StepHead({ title, onBack }: { title: string; onBack: () => void }) {
  return (
    <div className="flex items-center gap-2">
      <Button variant="ghost" size="sm" icon="ArrowLeft" onClick={onBack}>{BUILD_WORDS.back}</Button>
      <h3 className="min-w-0 break-words text-sm font-semibold text-foreground">{title}</h3>
    </div>
  );
}

// ── Path b: the coding agent ───────────────────────────────────────────────

export function AgentPath({ onBack }: { onBack: () => void }) {
  const { access } = useAccess();
  const toast = useToast();
  // The Claude Code steps of Integrations, word for word (`agentClients`). No token, no new address.
  const claude = useMemo(() => agentClients(access.organization?.slug)[0], [access.organization?.slug]);
  const copy = (text: string) => {
    void navigator.clipboard.writeText(text).then(
      () => toast.show({ key: "build-app:copy", variant: "success", title: "Command copied" }),
      () => toast.show({ key: "build-app:copy", variant: "error", title: "Could not copy", description: text }),
    );
  };
  return (
    <div className="flex flex-col gap-4" data-build-agent="">
      <StepHead title={BUILD_WORDS.agentTitle} onBack={onBack} />
      <section className="flex flex-col gap-2">
        <h4 className="text-xs font-medium text-muted-foreground">1. Get the kit</h4>
        <p className="text-sm text-foreground">
          The kit holds the rules, the schemas and the types of a Studio app. Unzip it into your project.
        </p>
        <div>
          <Button variant="secondary" size="sm" icon="Download" href={OUTSIDE_KIT_HREF} download={outsideKitFileName()}
            title={OUTSIDE_KIT_TITLE}>
            {OUTSIDE_KIT_LABEL}
          </Button>
        </div>
      </section>
      <section className="flex flex-col gap-2" data-build-connect="">
        <h4 className="text-xs font-medium text-muted-foreground">2. Connect Claude Code</h4>
        <ol className="flex list-decimal flex-col gap-2 pl-5 text-sm text-foreground">
          {claude.steps.map((s) => (
            <li key={s.text}>
              <span className="break-words">{s.text}</span>
              {s.code ? (
                <div className="mt-1.5 flex items-center gap-2">
                  <code data-build-command="" className="min-w-0 flex-1 overflow-x-auto whitespace-nowrap rounded-md border border-border bg-muted px-2.5 py-1.5 font-mono text-xs">
                    {s.code}
                  </code>
                  <Button variant="ghost" size="icon-sm" icon="Copy" onClick={() => copy(s.code!)} aria-label="Copy the command" />
                </div>
              ) : null}
              {s.note ? <p className="mt-1.5 text-xs text-muted-foreground">{s.note}</p> : null}
            </li>
          ))}
        </ol>
        <p className="text-sm text-foreground" data-build-tools="">{AGENT_TOOLS_LINE}</p>
        <p className="text-xs text-muted-foreground">
          Other agents, and the connections that you made, are in{" "}
          <a href={AGENT_SETUP_HREF} className="text-primary underline-offset-2 hover:underline">Integrations, AI agents</a>.
        </p>
      </section>
    </div>
  );
}

// ── Path c: the upload ─────────────────────────────────────────────────────

export function UploadPath({ onBack, onOpen, onOff }: { onBack: () => void; onOpen: (id: string) => void; onOff: () => void }) {
  const input = useRef<HTMLInputElement | null>(null);
  const [state, setState] = useState<UploadState>({ at: "idle" });
  const [name, setName] = useState("");
  const [saving, setSaving] = useState(false);
  // A save that the server refused, or that did not reach it. The checked folder and the name stay,
  // so the member can save again (review F5).
  const [saveError, setSaveError] = useState<UploadRefusal | null>(null);
  // The newest pick wins: an answer for an older zip is dropped (M17).
  const seq = useRef(0);
  const saveRef = useRef<((name: string) => Promise<Awaited<ReturnType<typeof createFromFolder>>>) | null>(null);
  // Escape or Back unmounts this part. An answer that comes later opens no page and sets no state (review F4).
  const alive = useRef(true);
  useEffect(() => {
    alive.current = true;
    return () => {
      alive.current = false;
    };
  }, []);
  const current = (mine: number) => alive.current && mine === seq.current;

  const refuse = (refusal: UploadRefusal, file: string, folder: AppFolder | null) => {
    if (refusal.kind === "off") onOff();
    setState({ at: "answer", file, folder, refusal });
  };

  async function pick(file: File) {
    const mine = ++seq.current;
    saveRef.current = null;
    setSaveError(null);
    setState({ at: "reading", file: file.name });
    let folder: AppFolder;
    try {
      folder = await readAppFolder(new Uint8Array(await file.arrayBuffer()), file.name);
    } catch (err) {
      if (!current(mine)) return;
      const message = err instanceof FolderRefusal ? err.message : "This file could not be read. Nothing was sent.";
      setState({ at: "refused", file: file.name, message });
      return;
    }
    if (!current(mine)) return;
    setName(folder.suggestedName);
    setState({ at: "checking", file: file.name, folder });
    const answer = await checkFolder(folder.files);
    if (!current(mine)) return;
    if (!answer.ok) refuse(answer.refusal, file.name, folder);
    else {
      setState({ at: "checked", file: file.name, folder, check: answer.check });
      // One save for this folder. A double click sends one request (M3).
      saveRef.current = onceSave((appName: string) => createFromFolder(appName, folder.files));
    }
  }

  async function save() {
    if (state.at !== "checked" || !state.check.ok || !saveRef.current) return;
    const mine = seq.current;
    setSaving(true);
    setSaveError(null);
    try {
      const made = await saveRef.current(name.trim());
      const next = afterSave(made, current(mine));
      if (next.open !== null) onOpen(next.open);
      else if (next.error !== null) {
        if (next.error.kind === "off") onOff();
        setSaveError(next.error);
      }
    } finally {
      if (alive.current) setSaving(false);
    }
  }

  const folder = state.at === "checking" || state.at === "checked" ? state.folder : state.at === "answer" ? state.folder : null;
  const canSave = canSaveFolder(state, name, saving);

  return (
    <div className="flex flex-col gap-4" data-build-upload="" data-upload-state={state.at}>
      <StepHead title={BUILD_WORDS.uploadTitle} onBack={onBack} />
      <p className="text-sm text-muted-foreground" data-upload-step="">{UPLOAD_WORDS.step}</p>
      <div className="flex flex-wrap items-center gap-2">
        {/* The file input stays hidden behind the Button (AGENTS.md rule 3). */}
        <input
          ref={input}
          type="file"
          accept=".zip,application/zip"
          className="hidden"
          data-build-file=""
          onChange={(e) => {
            const f = e.target.files?.[0];
            e.target.value = "";
            if (f) void pick(f);
          }}
        />
        <Button variant="secondary" size="sm" icon="FolderUp" onClick={() => input.current?.click()}
          disabled={state.at === "reading" || state.at === "checking" || saving}>
          {state.at === "idle" ? BUILD_WORDS.uploadAction : "Choose another .zip"}
        </Button>
        {state.at !== "idle" && <span className="min-w-0 break-all text-xs text-muted-foreground">{state.file}</span>}
        <span role="status" className="text-xs text-muted-foreground">
          {state.at === "reading" && "Reading the zip..."}
          {state.at === "checking" && "Checking the folder..."}
          {saving && "Saving the draft..."}
        </span>
      </div>

      {state.at === "refused" && (
        <p role="alert" className="break-words text-sm text-destructive" data-upload-refused="">{state.message}</p>
      )}

      {folder && <FolderFacts folder={folder} />}

      {state.at === "checked" && <CheckResult check={state.check} />}

      {state.at === "answer" && <AnswerResult refusal={state.refusal} onOpen={onOpen} />}

      {saveError && <AnswerResult refusal={saveError} onOpen={onOpen} />}

      {state.at === "checked" && state.check.ok && (
        <label className="flex flex-col gap-1.5">
          <span className="text-xs font-medium text-muted-foreground">App name</span>
          <Input value={name} maxLength={MAX_APP_NAME} onChange={(e) => setName(e.target.value)} />
        </label>
      )}

      <div className="flex flex-wrap justify-end gap-2">
        <Button variant="primary" size="sm" disabled={!canSave} loading={saving} onClick={() => void save()} data-build-save="">
          Save as a draft
        </Button>
      </div>
    </div>
  );
}

function FolderFacts({ folder }: { folder: AppFolder }) {
  const count = Object.keys(folder.files).length;
  return (
    <div className="flex flex-col gap-1 text-xs text-muted-foreground" data-upload-facts="">
      <span>{count === 1 ? "1 file read." : `${count} files read.`}{folder.stripped ? ` The top folder ${folder.stripped}/ was taken away.` : ""}</span>
      {folder.dropped.length > 0 && (
        <div data-upload-dropped="">
          <span>Desktop files that were left out:</span>
          <ul className="mt-0.5 list-disc pl-5">
            {folder.dropped.map((p) => <li key={p} className="break-all">{p}</li>)}
          </ul>
        </div>
      )}
    </div>
  );
}

export function CheckResult({ check }: { check: FolderCheck }) {
  const view = checkView(check);
  return (
    <div className="flex flex-col gap-2" data-upload-check={check.ok ? "ok" : "problems"}>
      {check.ok ? (
        <p className="flex items-center gap-1.5 text-sm text-foreground">
          <Icon name="CircleCheck" size={14} className="text-success" /> The folder passed the check. Name the app, then save it.
        </p>
      ) : (
        <Problems lead="The folder has problems. Fix each one in your folder, then choose the zip again. Nothing was saved."
          problems={view.problems}>
          {view.notApp.length > 0 && (
            <div className="flex flex-col gap-1 text-xs text-foreground" data-upload-not-app="">
              {view.wholeKit && <p className="break-words" data-upload-whole-kit="">{CHECK_WORDS.wholeKit}</p>}
              <span>{CHECK_WORDS.notApp}</span>
              <ul className="max-h-40 list-disc overflow-y-auto pl-5">
                {view.notApp.map((p) => <li key={p} className="break-all">{p}</li>)}
              </ul>
            </div>
          )}
        </Problems>
      )}
      {view.kept.length > 0 && (
        <div className="text-xs text-muted-foreground" data-upload-other="">
          <span>{CHECK_WORDS.kept}</span>
          <ul className="mt-0.5 list-disc pl-5">
            {view.kept.map((p) => <li key={p} className="break-all">{p}</li>)}
          </ul>
        </div>
      )}
      {check.recordActions.added.length > 0 && (
        <p className="break-words text-xs text-muted-foreground" data-upload-record="">
          {`Studio adds ${check.recordActions.added.length === 1 ? "1 record action" : `${check.recordActions.added.length} record actions`}: ${check.recordActions.added.join(", ")}.`}
        </p>
      )}
    </div>
  );
}

function Problems({ lead, problems, children }: { lead: string; problems: string[]; children?: ReactNode }) {
  return (
    <div role="alert" className="flex flex-col gap-1 rounded-lg border border-destructive/30 bg-destructive/5 px-3 py-2" data-upload-problems="">
      <p className="text-sm text-destructive">{lead}</p>
      {problems.length > 0 && (
        <ul className="list-disc pl-5 text-xs text-foreground">
          {problems.map((p, i) => <li key={`${i}:${p}`} className="break-words">{p}</li>)}
        </ul>
      )}
      {children}
    </div>
  );
}

function AnswerResult({ refusal, onOpen }: { refusal: UploadRefusal; onOpen: (id: string) => void }) {
  if (refusal.kind === "problems") {
    return <Problems lead={refusal.message} problems={refusal.problems.map(problemLine)} />;
  }
  return (
    <div role="alert" className="flex flex-col gap-1 text-sm text-destructive" data-upload-answer={refusal.kind}>
      <p className="break-words">{refusal.message}</p>
      {refusal.kind === "package-exists" && refusal.packageId && (
        <div>
          <Button variant="secondary" size="sm" onClick={() => onOpen(refusal.packageId!)}>Open the draft that you have</Button>
        </div>
      )}
    </div>
  );
}
