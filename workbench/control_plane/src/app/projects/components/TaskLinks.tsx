"use client";

/**
 * The task card's Links section (WS-57 TR-2, `specs/task_references.md`).
 *
 * A task's pull requests, issues, commits, branches, comments, docs and plain
 * URLs. Paste a link into the field and it is added at once; type one and
 * press Enter. The gateway classifies it (`routes/projects/refs.py`) and, for
 * a GitHub pull request or issue, reads its title and state through the
 * organization's GitHub connection. A person, the chat agent (`add_task_ref`)
 * and, later, an outside agent over MCP (EA-6) all write this one list.
 *
 * Each row opens its link in a new tab, so the task stays where it is. The
 * drawing rules (icon, state chip, names) are `lib/taskLinks.ts`.
 *
 * WS-55 EA-13b (EA3-44): a link that an agent added reads "added by Claude
 * Code", and one that the GitHub App made reads "linked by GitHub"
 * (`refAddedBy`). A person's own link reads nothing more.
 */

import { useCallback, useEffect, useState } from "react";

import AppIcon from "@/components/Icon";
import Badge from "@/components/ui/Badge";
import Button from "@/components/ui/Button";
import { Input } from "@/components/ui/Input";
import { useToast } from "@/components/ui/Toast";
import { failureWords } from "@/lib/failureWords";

import { refsApi, type TaskRefRow } from "../lib/api";
import { pastedLink, refAddedBy, refIcon, refNames, refState } from "../lib/taskLinks";
import { CrmRecordPicker } from "./CrmRecordPicker";

export function TaskLinks({
  taskId,
  onCount,
  inputRef,
}: {
  taskId: string;
  /** The row count, for the section header. */
  onCount?: (count: number) => void;
  /** The add field, so the body's Link button can put the cursor in it. */
  inputRef?: React.Ref<HTMLInputElement>;
}) {
  const [rows, setRows] = useState<TaskRefRow[]>([]);
  const [draft, setDraft] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  // CRX 8a: this member may link a CRM record.
  const [crm, setCrm] = useState(false);
  const [picking, setPicking] = useState(false);
  const toast = useToast();
  // A failed read says so: "no links" would be a false answer.
  const [unread, setUnread] = useState(false);

  useEffect(() => {
    let live = true;
    refsApi
      .list(taskId)
      .then((res) => {
        if (!live) return;
        setRows(res.rows);
        setCrm(res.crm === true);
      })
      .catch(() => {
        // The card still opens. The section says the read failed.
        if (live) setUnread(true);
      });
    return () => {
      live = false;
    };
  }, [taskId]);

  useEffect(() => {
    onCount?.(rows.length);
  }, [rows.length, onCount]);

  const add = useCallback(
    async (url: string) => {
      const value = url.trim();
      if (!value || busy) return;
      setBusy(true);
      setError(null);
      try {
        const row = await refsApi.add(taskId, value);
        // A second add of one URL answers with the row already there.
        setRows((current) =>
          current.some((r) => r.id === row.id)
            ? current.map((r) => (r.id === row.id ? row : r))
            : [...current, row],
        );
        setDraft("");
      } catch (err) {
        // Keep what was pasted or typed, so a fix is one edit away.
        setDraft(value);
        setError(err instanceof Error ? err.message : "Couldn't add the link.");
      } finally {
        setBusy(false);
      }
    },
    [taskId, busy],
  );

  /** The Undo of an unlink. It is its own write, so a busy field does not drop it. */
  async function relink(row: TaskRefRow) {
    try {
      const back = await refsApi.add(taskId, row.url);
      setRows((current) => (current.some((r) => r.id === back.id) ? current : [...current, back]));
    } catch (err) {
      toast.show({
        key: `task-crm-link:${taskId}`,
        variant: "error",
        title: failureWords(err, "Could not link the CRM record again. Try again."),
      });
    }
  }

  async function remove(row: TaskRefRow) {
    setRows((current) => current.filter((r) => r.id !== row.id));
    try {
      await refsApi.remove(taskId, row.id);
      // CRX 8a: the link to a customer has an Undo, as it has on the record.
      if (row.kind === "crm_record") {
        toast.show({
          key: `task-crm-link:${taskId}`,
          variant: "success",
          title: "CRM record unlinked.",
          timeout: 10_000,
          action: { label: "Undo", onClick: () => void relink(row) },
        });
      }
    } catch (err) {
      // Put it back, and say why.
      setRows((current) => (current.some((r) => r.id === row.id) ? current : [...current, row]));
      setError(err instanceof Error ? err.message : "Couldn't remove the link.");
    }
  }

  return (
    <div className="space-y-1">
      {unread ? (
        <p className="text-xs text-muted-foreground">Couldn&apos;t load the links. Reopen the task to try again.</p>
      ) : null}
      {rows.map((row) => {
        const { main, aside } = refNames(row);
        const state = refState(row.state);
        const addedBy = refAddedBy(row);
        return (
          <div
            key={row.id}
            className="group flex items-center gap-2 rounded-md border border-border bg-card p-1.5 text-xs"
          >
            <a
              href={row.url}
              target="_blank"
              rel="noopener noreferrer"
              title={row.url}
              className="flex min-w-0 flex-1 items-center gap-2 text-left hover:text-primary"
            >
              <AppIcon name={refIcon(row)} className="h-3.5 w-3.5 shrink-0 text-muted-foreground" />
              {/* EA-13b: who added the link sits on a second line, so the
                  title keeps the width of the row. */}
              <span className="flex min-w-0 flex-1 flex-col">
                <span className="flex min-w-0 items-center gap-2">
                  <span className="min-w-0 truncate text-foreground">{main}</span>
                  {aside ? <span className="shrink-0 text-muted-foreground">{aside}</span> : null}
                </span>
                {addedBy ? (
                  <span className="truncate text-[10px] text-muted-foreground" data-ref-added-by>
                    {addedBy}
                  </span>
                ) : null}
              </span>
            </a>
            {state ? (
              <Badge tone={state.tone} title={`${row.label} is ${state.label.toLowerCase()}`}>
                {state.label}
              </Badge>
            ) : null}
            {/* CRX 8a: only a member who can open the CRM takes off a CRM link. */}
            {row.kind === "crm_record" && !crm ? null : (
              <Button
                variant="ghost"
                size="icon-xs"
                icon="X"
                aria-label={`Remove the link ${main}`}
                title="Remove this link"
                onClick={() => void remove(row)}
              />
            )}
          </div>
        );
      })}
      <Input
        ref={inputRef}
        icon="Link"
        value={draft}
        // Not `disabled` while adding: a disabled field drops the focus.
        // `add` ignores a second Enter until the first one answers.
        aria-busy={busy}
        onChange={(e) => {
          setDraft(e.target.value);
          if (error) setError(null);
        }}
        onPaste={(e) => {
          // A paste of one link into an empty field adds it at once.
          if (draft.trim()) return;
          const url = pastedLink(e.clipboardData.getData("text"));
          if (!url) return;
          e.preventDefault();
          void add(url);
        }}
        onKeyDown={(e) => {
          if (e.key === "Enter") {
            e.preventDefault();
            void add(draft);
          }
        }}
        placeholder="Paste a link: a pull request, an issue, a commit, a doc…"
        aria-label="Add a link"
      />
      {crm ? (
        picking ? (
          <CrmRecordPicker
            onPick={(url) => {
              setPicking(false);
              void add(url);
            }}
            onCancel={() => setPicking(false)}
          />
        ) : (
          <Button variant="ghost" size="sm" icon="Handshake" onClick={() => setPicking(true)}>
            Link a CRM record
          </Button>
        )
      ) : null}
      {error ? (
        <p role="alert" className="text-xs text-destructive">
          {error}
        </p>
      ) : null}
    </div>
  );
}
