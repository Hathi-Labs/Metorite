"use client";

/**
 * SEM-16a (task 3746, spec `semantic_model.md` §10.14): the data model part of
 * the side panel of an MCP server, under its chat part. An admin sees:
 *
 * - the draft of the model, by section and part, as a diff against the
 *   approved version. Each item says New or No change. A new item has Accept
 *   and Reject, and an item with no change has Reject, at the end of its row.
 *   An item that the draft lost shows as removed.
 * - the two lists of §10.12: "Links the sample shows" and "Questions", with
 *   "Yes, they link" and "No".
 * - Approve, behind a confirm step that names the counts, and "Read it again".
 * - a warning line when the approved model or the draft came from a source
 *   that is not trusted.
 *
 * The panel sends ids only. It shows no figure: the read holds none. It draws
 * nothing for a member without `integrations:manage`, nothing with the flag
 * off, and nothing until the first read answers. After each act it reads the
 * draft again. `../lib/mcpModel.ts` holds every rule and every word. Fence:
 * `McpModelSection.test.tsx`.
 *
 * SEM-18b-2 (task 6385): the same section shows the model of an API
 * connection. Its `target` names the connection (`ModelTarget`), and each
 * request goes to the proxy path of that kind. The view is the same.
 */

import { useRef, useState } from "react";

import Button from "@/components/ui/Button";
import ConfirmDialog from "@/components/ui/ConfirmDialog";
import { useCachedResource } from "@/lib/useCachedResource";

import { approveMcpModel, getMcpModel, readMcpModelAgain, setMcpModelPart } from "../lib/api";
import {
  ACT_MESSAGES,
  CHANGE_LABEL,
  LINKS_HEADING,
  MODEL_DRAFT_UNTRUSTED,
  MODEL_FAILED,
  MODEL_HEADING,
  MODEL_NO_BASE,
  MODEL_NO_DRAFT,
  MODEL_NONE,
  MODEL_UNTRUSTED,
  NO_LINK,
  PART_LABEL,
  QUESTIONS_HEADING,
  SECTION_LABEL,
  YES_LINK,
  approveConfirmCopy,
  approvedMessage,
  itemLine,
  readAgainConfirmCopy,
  joinLine,
  joinVerdict,
  modelKey,
  type ActMessage,
  type McpModel,
  type ModelJoin,
  type ModelTarget,
  type VerdictBody,
} from "../lib/mcpModel";

/** Which act is on its way: an item id, `approve` or `again`. */
export type ModelBusy = string | null;

/** The confirm step that is open. */
export type ModelConfirm = "approve" | "again" | null;

export interface ModelViewProps {
  model: McpModel | null;
  canManage: boolean;
  failed?: boolean;
  busy: ModelBusy;
  message: ActMessage | null;
  /** The name of the system that people see, for the words of a confirm step. */
  label?: string;
  /** Which confirm step is open: Approve, "Read it again", or none. */
  confirming?: ModelConfirm;
  onConfirming?: (open: ModelConfirm) => void;
  onVerdict: (body: VerdictBody) => void;
  onApprove: (version: number) => void;
  onReadAgain: () => void;
}

const BAD_MESSAGES: ReadonlySet<ActMessage> = new Set(["off", "stale", "refused", "failed"]);

function joinList(
  heading: string,
  mark: string,
  rows: ModelJoin[],
  busy: ModelBusy,
  onVerdict: (body: VerdictBody) => void,
) {
  if (rows.length === 0) return null;
  return (
    <div className="flex flex-col gap-1" data-model-joins={mark}>
      <span className="text-xs text-muted-foreground">{heading}</span>
      <ul className="flex flex-col gap-2 text-sm">
        {rows.map((j) => (
          <li key={j.id} className="flex flex-col gap-1" data-model-join={j.id}>
            <span className="min-w-0 break-words text-foreground [overflow-wrap:anywhere]">{joinLine(j)}</span>
            <span className="flex flex-wrap gap-2">
              <Button
                variant="secondary"
                size="sm"
                loading={busy === `${j.id}:accept`}
                disabled={busy !== null}
                onClick={() => onVerdict(joinVerdict(j, true))}
                data-model-yes={j.id}
              >
                {YES_LINK}
              </Button>
              <Button
                variant="secondary"
                size="sm"
                loading={busy === `${j.id}:reject`}
                disabled={busy !== null}
                onClick={() => onVerdict(joinVerdict(j, false))}
                data-model-no={j.id}
              >
                {NO_LINK}
              </Button>
            </span>
          </li>
        ))}
      </ul>
    </div>
  );
}

/** The section as a pure view of one read. */
export function ModelView({
  model,
  canManage,
  failed,
  busy,
  message,
  label = "",
  confirming = null,
  onConfirming = () => {},
  onVerdict,
  onApprove,
  onReadAgain,
}: ModelViewProps) {
  if (!canManage) return null;
  if (!model && !failed) return null;
  const draft = model?.draft ?? null;
  return (
    <section className="flex flex-col gap-3 border-t border-border pt-4" data-mcp-model={model?.state ?? "error"}>
      <h3 className="text-sm font-medium text-foreground">{MODEL_HEADING}</h3>
      {!model ? (
        <p className="text-sm text-foreground">{MODEL_FAILED}</p>
      ) : (
        <>
          {model.approved?.untrusted ? (
            <p
              className="rounded-lg border border-warning/30 bg-warning/10 px-3 py-2 text-xs text-foreground"
              data-model-untrusted=""
            >
              {MODEL_UNTRUSTED}
            </p>
          ) : null}
          {model.state === "none" ? <p className="text-sm text-foreground">{MODEL_NONE}</p> : null}
          {model.state === "approved" ? (
            <p className="text-sm text-foreground">
              {`Version ${model.approved?.version ?? ""} is approved. ${MODEL_NO_DRAFT}`}
            </p>
          ) : null}
          {draft?.untrusted ? (
            <p
              className="rounded-lg border border-warning/30 bg-warning/10 px-3 py-2 text-xs text-foreground"
              data-model-draft-untrusted=""
            >
              {MODEL_DRAFT_UNTRUSTED}
            </p>
          ) : null}
          {draft ? (
            <p className="text-xs text-muted-foreground" data-model-draft={draft.version}>
              {model.approved
                ? `Draft version ${draft.version}, compared with approved version ${model.approved.version}.`
                : `Draft version ${draft.version}. ${MODEL_NO_BASE}`}
            </p>
          ) : null}
          {model.sections.map((s) => (
            <div key={s.section} className="flex flex-col gap-2" data-model-section={s.section}>
              <span className="text-xs font-medium text-muted-foreground">{SECTION_LABEL[s.section]}</span>
              {s.parts.map((p) => (
                <div key={p.key} className="flex flex-col gap-1" data-model-part={`${s.section}.${p.key}`}>
                  <span className="text-xs text-muted-foreground">{PART_LABEL[p.key] ?? p.key}</span>
                  <ul className="flex flex-col gap-2 text-sm">
                    {p.items.map((i, n) => (
                      <li
                        key={`${i.id}:${n}`}
                        className="flex flex-wrap items-center justify-between gap-x-2 gap-y-1"
                        data-model-item={i.id}
                      >
                        <span className="flex min-w-0 flex-1 flex-wrap items-baseline gap-x-2">
                          <span className="min-w-0 break-words text-foreground [overflow-wrap:anywhere]">
                            {itemLine(s.section, p.key, i.item)}
                          </span>
                          <span className="text-[11px] text-muted-foreground" data-model-change={i.change}>
                            {CHANGE_LABEL[i.change]}
                          </span>
                        </span>
                        {draft ? (
                          <span className="ml-auto flex shrink-0 gap-1">
                            {i.change === "new" ? (
                              <Button
                                variant="secondary"
                                size="sm"
                                loading={busy === `${i.id}:accept`}
                                disabled={busy !== null}
                                onClick={() =>
                                  onVerdict({ section: s.section, key: p.key, item_id: i.id, verdict: "accept" })
                                }
                                data-model-accept={i.id}
                              >
                                Accept
                              </Button>
                            ) : null}
                            <Button
                              variant="secondary"
                              size="sm"
                              loading={busy === `${i.id}:reject`}
                              disabled={busy !== null}
                              onClick={() =>
                                onVerdict({ section: s.section, key: p.key, item_id: i.id, verdict: "reject" })
                              }
                              data-model-reject={i.id}
                            >
                              Reject
                            </Button>
                          </span>
                        ) : null}
                      </li>
                    ))}
                    {p.removed.map((r) => (
                      <li key={`removed:${r.id}`} className="flex flex-wrap items-baseline gap-x-2" data-model-removed={r.id}>
                        <span className="min-w-0 break-words text-muted-foreground line-through [overflow-wrap:anywhere]">
                          {itemLine(s.section, p.key, r.item)}
                        </span>
                        <span className="text-[11px] text-muted-foreground">Removed</span>
                      </li>
                    ))}
                  </ul>
                </div>
              ))}
            </div>
          ))}
          {joinList(LINKS_HEADING, "links", model.links, busy, onVerdict)}
          {joinList(QUESTIONS_HEADING, "questions", model.questions, busy, onVerdict)}
        </>
      )}
      <div role="status" aria-live="polite">
        {message ? (
          <p
            className={`rounded-lg border px-3 py-2 text-xs ${
              BAD_MESSAGES.has(message)
                ? "border-destructive/30 bg-destructive/10 text-destructive"
                : "border-success/30 bg-success/10 text-success"
            }`}
            data-model-message={message}
          >
            {ACT_MESSAGES[message]}
          </p>
        ) : null}
      </div>
      <div className="flex flex-wrap gap-2">
        {draft ? (
          <Button
            variant="primary"
            size="sm"
            icon="Check"
            loading={busy === "approve"}
            disabled={busy !== null}
            onClick={() => onConfirming("approve")}
            data-model-approve={draft.version}
          >
            Approve
          </Button>
        ) : null}
        {model ? (
          <Button
            variant="secondary"
            size="sm"
            icon="RefreshCw"
            loading={busy === "again"}
            disabled={busy !== null}
            onClick={() => (draft ? onConfirming("again") : onReadAgain())}
            data-model-again=""
          >
            Read it again
          </Button>
        ) : null}
      </div>
      {model && draft ? (
        <>
          <ConfirmDialog
            open={confirming === "approve"}
            {...approveConfirmCopy(model)}
            icon="Check"
            confirmLabel="Approve"
            confirmVariant="primary"
            busy={busy === "approve"}
            onCancel={() => onConfirming(null)}
            onConfirm={() => {
              onConfirming(null);
              onApprove(draft.version);
            }}
          />
          <ConfirmDialog
            open={confirming === "again"}
            {...readAgainConfirmCopy(label || "this system", draft.version)}
            icon="RefreshCw"
            confirmLabel="Read it again"
            confirmVariant="primary"
            busy={busy === "again"}
            onCancel={() => onConfirming(null)}
            onConfirm={() => {
              onConfirming(null);
              onReadAgain();
            }}
          />
        </>
      ) : null}
    </section>
  );
}

/** The section with its read and its acts. */
export default function McpModelSection({
  target,
  label,
  canManage,
}: {
  target: ModelTarget;
  label?: string;
  canManage: boolean;
}) {
  const named = target.kind === "mcp" ? Boolean(target.name) : Boolean(target.id);
  const read = useCachedResource(canManage && named ? modelKey(target) : null, () => getMcpModel(target));
  const [busy, setBusy] = useState<ModelBusy>(null);
  const [message, setMessage] = useState<ActMessage | null>(null);
  const [confirming, setConfirming] = useState<ModelConfirm>(null);
  const acting = useRef(false);

  async function act(mark: string, run: () => Promise<ActMessage>) {
    if (acting.current) return; // one request for each press
    acting.current = true;
    setBusy(mark);
    setMessage(null);
    try {
      setMessage(await run());
    } finally {
      acting.current = false;
      setBusy(null);
      read.refresh();
    }
  }

  const model = read.data ?? null;
  return (
    <ModelView
      model={model}
      canManage={canManage}
      failed={read.data === undefined && Boolean(read.error)}
      busy={busy}
      message={message}
      label={label || (target.kind === "mcp" ? target.name : "")}
      confirming={confirming}
      onConfirming={setConfirming}
      onVerdict={(body) => void act(`${body.item_id}:${body.verdict}`, () => {
        const version = model?.draft?.version;
        return version ? setMcpModelPart(target, version, body) : Promise.resolve<ActMessage>("refused");
      })}
      onApprove={(version) =>
        void act("approve", async () => approvedMessage(model, await approveMcpModel(target, version)))
      }
      onReadAgain={() => void act("again", () => readMcpModelAgain(target))}
    />
  );
}
