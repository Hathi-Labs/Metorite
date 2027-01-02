"use client";

/**
 * Settings → Rules for AI agents (WS-MCP SW-31b, task 7329).
 *
 * Spec: `project-docs/specs/agent_coordination.md` SW-31. The company's
 * written rules for agents, for the whole company, a space or a project.
 *
 * The page reads from top to bottom: what a rule is and who reads it, the
 * place ("Applies to"), the rules that an agent gets there, nearest first
 * with the built-in rules last, and then the box for the member's own rule,
 * with examples while nothing is saved. An example never saves by itself.
 * History shows only after the first save, and is append only.
 *
 * Who writes is the gateway's rule (`agent_guidance.py`). The whole company
 * needs `admin:settings:manage`, and a space or a project needs the write
 * floor of a lead. A member who cannot write reads the rules and gets one
 * sentence in place of the box. The router is dark behind
 * `AGENT_GUIDANCE_ORGS`, and its 404 draws the "not turned on" state.
 *
 * The last card is the switch of the work log of agent sessions
 * (`WorkLogCard`, SRV-5d). It has its own flag and its own right.
 */
import Link from "next/link";
import { useReducer, useState } from "react";

import { AppTopBar } from "@/components/AppTopBar";
import { useAccess } from "@/components/AccessProvider";
import Icon from "@/components/Icon";
import Button from "@/components/ui/Button";
import { Textarea } from "@/components/ui/Input";
import SectionCard from "@/components/ui/SectionCard";
import SelectButton from "@/components/ui/SelectButton";
import { Skeleton, SkeletonRows } from "@/components/ui/Skeleton";
import { hasCapability } from "@/lib/access";
import { buildProjectTree, type ProjectTree } from "@/lib/accessTree";
import { put } from "@/lib/dataCache";
import { ASSISTANT_NAME } from "@/lib/shell/assistant";
import { useCachedResource } from "@/lib/useCachedResource";

import { GuidanceHistory } from "./GuidanceHistory";
import { RulesInForce } from "./RulesInForce";
import WorkLogCard from "./WorkLogCard";
import {
  EMPTY_EDITOR,
  GUIDANCE_MAX,
  HISTORY_LIMIT,
  ORG_SCOPE,
  ORG_WRITE_CAPABILITY,
  RULE_EXAMPLES,
  WHAT_A_RULE_IS,
  addExample,
  counter,
  editorReducer,
  editorText,
  effectiveKey,
  effectiveReadOf,
  historyKey,
  historyReadOf,
  projectIdOf,
  saveFailure,
  scopeOptions,
  whoReads,
  writeRefusal,
  type EffectiveRules,
  type GuidanceRead,
  type GuidanceVersion,
  type NodeFacts,
} from "./guidance";

async function readTree(): Promise<ProjectTree> {
  const res = await fetch("/api/projects/tree", { cache: "no-store" });
  if (!res.ok) throw new Error("Could not load your spaces and projects.");
  return buildProjectTree(await res.json());
}

async function readNode(projectId: string): Promise<NodeFacts> {
  const res = await fetch(`/api/projects/nodes/${encodeURIComponent(projectId)}`, { cache: "no-store" });
  if (!res.ok) throw new Error("Could not check who can change this project.");
  return (await res.json()) as NodeFacts;
}

async function readHistory(projectId: string | null): Promise<GuidanceRead> {
  const res = projectId
    ? await fetch(
        `/api/agent-guidance/history?project_id=${encodeURIComponent(projectId)}&limit=${HISTORY_LIMIT}`,
        { cache: "no-store" },
      )
    : await fetch(`/api/agent-guidance/history?limit=${HISTORY_LIMIT}`, { cache: "no-store" });
  return historyReadOf(res.status, await res.json().catch(() => null));
}

async function readEffective(projectId: string | null): Promise<EffectiveRules> {
  const res = projectId
    ? await fetch(`/api/agent-guidance/effective?project_id=${encodeURIComponent(projectId)}`, {
        cache: "no-store",
      })
    : await fetch("/api/agent-guidance/effective", { cache: "no-store" });
  return effectiveReadOf(res.status, await res.json().catch(() => null));
}

export default function AgentsSettingsPage() {
  const { access } = useAccess();
  const canManageOrg = hasCapability(access, ORG_WRITE_CAPABILITY);

  const [scope, setScope] = useState<string>(ORG_SCOPE);
  const [editor, dispatch] = useReducer(editorReducer, EMPTY_EDITOR);

  const projectId = projectIdOf(scope);
  const tree = useCachedResource("agent-guidance/tree", readTree);
  const node = useCachedResource(projectId ? `agent-guidance/node/${projectId}` : null, () =>
    readNode(projectId as string),
  );
  const history = useCachedResource(historyKey(projectId), () => readHistory(projectId));
  const effective = useCachedResource(effectiveKey(projectId), () => readEffective(projectId));

  const options = scopeOptions(tree.data);
  const rows = history.data?.kind === "ok" ? history.data.rows : [];
  const { text, dirty } = editorText(editor, scope, rows);
  const count = counter(text);
  const refusal = writeRefusal({
    projectId,
    canManageOrg,
    node: node.data,
    nodeFailed: !!node.error && !node.data,
  });
  const off = history.data?.kind === "off";
  const ready = history.data?.kind === "ok";
  // The note and the "Saving…" belong to one scope. Another scope shows neither.
  const saving = editor.saving === scope;
  const note = editor.note?.scope === scope ? editor.note : null;

  const save = async () => {
    if (editor.saving || refusal || count.over || !dirty || !ready) return;
    const at = scope;
    const pid = projectId;
    const before = rows;
    dispatch({ type: "save-start", scope: at });
    try {
      const res = await fetch("/api/agent-guidance", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ project_id: pid, body: text }),
      });
      const data = (await res.json().catch(() => null)) as (GuidanceVersion & { detail?: unknown }) | null;
      if (!res.ok || !data) {
        dispatch({ type: "save-failed", scope: at, text: saveFailure(res.status, data?.detail, text.length) });
        return;
      }
      // The new version heads the list at once. The next read confirms it.
      // The draft stays until the head shows this id (`editorText`).
      put<GuidanceRead>(historyKey(pid), { kind: "ok", rows: [data, ...before] });
      dispatch({ type: "save-done", scope: at, id: data.id, version: data.version });
      effective.refresh();
    } catch {
      dispatch({ type: "save-failed", scope: at, text: saveFailure(0, null) });
    }
  };

  // An admin reaches this page from the Organisation bar. Any other member
  // reaches it from the account menu, and Organisation is admin-only.
  const back = access.is_admin
    ? { href: "/settings/organization", label: "Back to Organisation" }
    : { href: "/settings", label: "Back to Settings" };

  const place = options.find((o) => o.value === scope);
  const placeName = projectId ? (place?.label ?? "this project") : "the whole company";
  const product = ASSISTANT_NAME;
  // The facts of a project decide the box, so a wait draws no box yet.
  const deciding = !!projectId && !node.data && !node.error;
  const nothingSaved = !(rows[0]?.body ?? "").trim();

  return (
    <div className="flex h-full flex-col">
      {/* The page's title bar (owner, 2026-10-10), with its way back. */}
      <AppTopBar back={back} title="Rules for AI agents" icon="Bot" />

      <div className="flex-1 overflow-y-auto px-4 py-4 sm:px-6">
        <div className="mx-auto flex max-w-3xl flex-col gap-4">
          <div className="flex flex-col gap-1">
            <p className="text-sm text-foreground">{WHAT_A_RULE_IS}</p>
            <p className="text-xs text-muted-foreground">{whoReads(product, !!effective.data?.mira)}</p>
          </div>

          {off ? (
            <div className="flex flex-col items-start gap-2 rounded-lg border border-border bg-secondary/30 px-4 py-5">
              <span className="flex items-center gap-2 text-sm font-medium text-foreground">
                <Icon name="PowerOff" size={15} className="text-muted-foreground" />
                Rules for AI agents are not turned on for your company.
              </span>
              <p className="text-xs text-muted-foreground">
                Agents work with the built-in rules until it is on. When it is on, you write your rules here.
              </p>
            </div>
          ) : (
            <>
              <div className="flex max-w-md flex-col gap-1">
                <span className="text-xs text-muted-foreground">Applies to</span>
                <SelectButton
                  label="Applies to"
                  value={scope}
                  defaultValue={ORG_SCOPE}
                  options={options}
                  onChange={setScope}
                  filterAbove={8}
                  widthClass="w-full sm:w-80"
                />
                {tree.error && !tree.data && (
                  <span className="text-xs text-muted-foreground">
                    {tree.error} You can still write the rules for the whole company.
                  </span>
                )}
              </div>

              <SectionCard title="Rules an agent gets here">
                {effective.data ? (
                  <RulesInForce rules={effective.data} product={product} />
                ) : effective.error ? (
                  <ReadFailed message={effective.error} onRetry={effective.refresh} />
                ) : (
                  <SkeletonRows count={3} />
                )}
              </SectionCard>

              {history.error && !history.data && (
                <ReadFailed message={history.error} onRetry={history.refresh} />
              )}

              {history.loading || (ready && deciding) ? (
                <div aria-busy="true">
                  <Skeleton className="h-40 w-full" />
                </div>
              ) : ready && refusal ? (
                <p className="text-xs text-muted-foreground">{refusal}</p>
              ) : ready ? (
                <SectionCard
                  title={`Your rule for ${placeName}`}
                  description="Write it as you would tell a new colleague."
                >
                  <div className="flex flex-col gap-3">
                    {nothingSaved && (
                      <div className="flex flex-col gap-1.5">
                        <span className="text-xs text-muted-foreground">
                          Start from an example. Click one to copy it into the box. Nothing is saved until you press
                          Save.
                        </span>
                        <ul className="grid gap-1.5 sm:grid-cols-2">
                          {RULE_EXAMPLES.map((example) => (
                            <li key={example} className="flex">
                              <Button
                                variant="secondary"
                                size="none"
                                layout="flex w-full items-start gap-2 text-left"
                                className="px-2.5 py-2 text-xs"
                                onClick={() => dispatch({ type: "edit", scope, text: addExample(text, example) })}
                              >
                                <Icon name="Plus" size={13} className="mt-0.5 shrink-0" />
                                <span>{example}</span>
                              </Button>
                            </li>
                          ))}
                        </ul>
                      </div>
                    )}
                    <Textarea
                      id="guidance-body"
                      value={text}
                      onChange={(e) => dispatch({ type: "edit", scope, text: e.target.value })}
                      rows={8}
                      spellCheck
                      aria-label={`Your rule for ${placeName}`}
                      aria-invalid={count.over || undefined}
                      aria-describedby="guidance-count guidance-note"
                      placeholder="For example: Ask me before you email a customer."
                    />
                    <div className="flex flex-wrap items-center gap-2">
                      <span
                        id="guidance-count"
                        className={`text-xs ${count.over ? "text-destructive" : "text-muted-foreground"}`}
                      >
                        {count.label}
                      </span>
                      <span className="ml-auto flex items-center gap-2">
                        {dirty && (
                          <Button
                            size="sm"
                            variant="ghost"
                            onClick={() => dispatch({ type: "discard", scope })}
                            disabled={saving}
                          >
                            Discard changes
                          </Button>
                        )}
                        <Button
                          size="sm"
                          icon="Check"
                          onClick={() => void save()}
                          loading={saving}
                          disabled={count.over || !dirty}
                        >
                          {saving ? "Saving…" : "Save"}
                        </Button>
                      </span>
                    </div>
                    <p id="guidance-note" role="status" className="min-h-4 text-xs">
                      {note ? (
                        <span className={note.kind === "error" ? "text-destructive" : "text-success"}>{note.text}</span>
                      ) : count.over ? (
                        <span className="text-destructive">
                          Make the text shorter than {GUIDANCE_MAX.toLocaleString("en-US")} characters to save it.
                        </span>
                      ) : null}
                    </p>
                  </div>
                </SectionCard>
              ) : null}

              {ready && (
                <GuidanceHistory
                  rows={rows}
                  openId={editor.open?.scope === scope ? editor.open.id : null}
                  onOpen={(id) => dispatch({ type: "open", scope, id })}
                  onUse={
                    refusal
                      ? undefined
                      : (body) => {
                          dispatch({ type: "use", scope, text: body });
                          document.getElementById("guidance-body")?.focus();
                        }
                  }
                />
              )}
            </>
          )}

          <p className="text-xs text-muted-foreground">
            No AI agent connected yet?{" "}
            <Link href="/integrations?view=agents" className="text-primary hover:underline">
              Connect your AI agents
            </Link>
          </p>

          {/* Last, so its late arrival moves nothing (DESIGN_SYSTEM.md M1). */}
          <WorkLogCard />
        </div>
      </div>
    </div>
  );
}

function ReadFailed({ message, onRetry }: { message: string; onRetry: () => void }) {
  return (
    <div
      role="alert"
      className="flex items-start gap-2 rounded-lg border border-destructive/30 bg-destructive/10 px-3 py-2 text-xs text-destructive"
    >
      <span className="flex-1">{message}</span>
      <Button size="sm" variant="secondary" onClick={onRetry}>
        Try again
      </Button>
    </div>
  );
}
