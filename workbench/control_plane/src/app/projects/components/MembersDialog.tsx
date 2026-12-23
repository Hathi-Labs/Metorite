"use client";

/**
 * Projects · the Members dialog (WS-64 PJM-2, D-OP-18).
 *
 * Spec: `project-docs/specs/one_projects_app.md` §9f.3 rule 7. It answers two
 * questions in one place: who can see this project, and who runs it.
 *
 * `MembersView` draws one state from props and calls nothing, so a test draws
 * each state. `MembersDialog` holds the calls. Each write is one grant route
 * (`projectsApi.grantAccess` and `revokeAccess`), and the server decides. A
 * refusal shows in the dialog, in the words of the server.
 *
 * Drawn from the house primitives (`DESIGN_SYSTEM.md`).
 */

import { useState } from "react";

import Icon from "@/components/Icon";
import { PersonAvatar } from "@/components/room/Identity";
import Button from "@/components/ui/Button";
import ConfirmDialog from "@/components/ui/ConfirmDialog";
import Modal from "@/components/ui/Modal";
import SearchPicker, { type SearchHit } from "@/components/ui/SearchPicker";
import SelectButton from "@/components/ui/SelectButton";
import { fetchDirectory } from "@/lib/rooms";

import { projectsApi } from "../lib/api";
import {
  type MemberRole,
  type MembersRead,
  type ProjectMember,
  ROLE_OPTIONS,
  audienceOf,
  canChange,
  canJoin,
  canLeave,
  everyoneLabel,
  leaveCopy,
  memberHint,
  memberName,
  memberSections,
  openAboveNote,
  readOnlyNote,
  roleLabel,
} from "../lib/projectMembers";

const NOTE = "text-[11px] leading-snug text-muted-foreground";

/** The people and the groups that have no grant on this project yet. */
async function searchDirectory(query: string, held: ReadonlySet<string>): Promise<SearchHit[]> {
  const found = await fetchDirectory(query);
  return found
    .filter((d) => !held.has(d.subject.toLowerCase()))
    .slice(0, 8)
    .map((d) => ({
      id: d.subject,
      name: d.displayName || d.subject,
      hint:
        d.kind === "group"
          ? `Group · ${d.memberCount ?? 0} ${d.memberCount === 1 ? "person" : "people"}`
          : d.subject,
    }));
}

function MemberRow({
  read,
  member,
  busy,
  onRole,
  onRemove,
}: {
  read: MembersRead;
  member: ProjectMember;
  busy: boolean;
  onRole: (m: ProjectMember, role: MemberRole) => void;
  onRemove: (m: ProjectMember) => void;
}) {
  const name = memberName(member);
  const editable = canChange(read, member);
  return (
    <li className="flex min-h-10 items-center gap-2.5 py-1">
      {member.kind === "group" ? (
        <span className="inline-flex h-6 w-6 shrink-0 items-center justify-center rounded-full bg-secondary text-muted-foreground">
          <Icon name="Users" className="h-3 w-3" />
        </span>
      ) : (
        <PersonAvatar email={member.subject} displayName={name} />
      )}
      <span className="min-w-0 flex-1">
        <span className="block truncate text-sm text-foreground">
          {name}
          {member.you ? <span className="text-muted-foreground"> (you)</span> : null}
        </span>
        <span className="block truncate text-[11px] text-muted-foreground">
          {memberHint(member)}
        </span>
      </span>
      {member.lead ? (
        <span className="shrink-0 text-xs text-muted-foreground">Project lead</span>
      ) : editable ? (
        <SelectButton
          label={`Role of ${name}`}
          value={member.role}
          defaultValue={member.role}
          options={ROLE_OPTIONS}
          widthClass="w-[9.5rem]"
          align="end"
          disabled={busy}
          onChange={(role) => {
            if (role !== member.role) onRole(member, role as MemberRole);
          }}
        />
      ) : (
        <span className="shrink-0 text-xs text-muted-foreground">{roleLabel(member.role)}</span>
      )}
      {canLeave(member) ? (
        <Button variant="ghost" size="sm" disabled={busy} onClick={() => onRemove(member)}>
          Leave
        </Button>
      ) : editable ? (
        <Button
          variant="ghost"
          size="icon-sm"
          icon="X"
          aria-label={`Remove ${name}`}
          title={`Remove ${name}`}
          disabled={busy}
          onClick={() => onRemove(member)}
        />
      ) : read.may_write ? (
        // Keeps the roles in one column when a row above has no remove button.
        <span aria-hidden className="w-7 shrink-0" />
      ) : null}
    </li>
  );
}

export function MembersView({
  read,
  busy,
  error,
  search,
  onAudience,
  onAdd,
  onRole,
  onRemove,
  onJoin,
}: {
  read: MembersRead;
  busy: boolean;
  error: string | null;
  search: (query: string) => Promise<SearchHit[]>;
  onAudience: (next: "members" | "company") => void;
  onAdd: (subject: string, role: MemberRole) => void;
  onRole: (m: ProjectMember, role: MemberRole) => void;
  onRemove: (m: ProjectMember) => void;
  onJoin: () => void;
}) {
  const [pick, setPick] = useState<SearchHit | null>(null);
  const [role, setRole] = useState<MemberRole>("member");
  const audience = audienceOf(read);
  const rows = read.rows ?? [];
  const above = openAboveNote(read);
  return (
    <div className="space-y-4 p-3">
      <div className="space-y-1">
        <div className="space-y-1">
          <span className="block text-xs text-muted-foreground">Who can see this project</span>
          {read.may_write && !above ? (
            <SelectButton
              label="Who can see this project"
              value={audience}
              defaultValue="members"
              options={[
                { value: "members", label: "Only members" },
                { value: "company", label: everyoneLabel(read) },
              ]}
              widthClass="w-full"
              disabled={busy}
              onChange={(next) => {
                if (next !== audience) onAudience(next as "members" | "company");
              }}
            />
          ) : (
            <span className="text-sm text-foreground">
              {audience === "company" ? everyoneLabel(read) : "Only members"}
            </span>
          )}
        </div>
        {above ? <p className={NOTE}>{above}</p> : null}
      </div>

      {canJoin(read) ? (
        <div className="flex items-center gap-2">
          <span className="min-w-0 flex-1 text-xs text-muted-foreground">
            You can see this project, and you are not in it.
          </span>
          <Button size="sm" disabled={busy} onClick={onJoin}>
            Join
          </Button>
        </div>
      ) : null}

      {read.may_write ? (
        <div className="flex flex-wrap items-start gap-2">
          <div className="min-w-[12rem] flex-1">
            <SearchPicker
              label="Person or group"
              aria-label="Add people or a group"
              placeholder="Add people or a group"
              search={search}
              searchKey={rows.map((r) => r.subject).join(",")}
              value={pick}
              onChange={setPick}
              clearable
              openOnFocus={false}
              disabled={busy}
            />
          </div>
          <SelectButton
            label="Role of the new member"
            value={role}
            defaultValue="member"
            options={ROLE_OPTIONS}
            widthClass="w-[9.5rem]"
            align="end"
            disabled={busy}
            onChange={(next) => setRole(next as MemberRole)}
          />
          <Button
            size="sm"
            disabled={busy || !pick}
            onClick={() => {
              if (!pick) return;
              onAdd(pick.id, role);
              setPick(null);
              setRole("member");
            }}
          >
            Add
          </Button>
        </div>
      ) : (
        <p className={NOTE}>{readOnlyNote(read)}</p>
      )}

      {error ? (
        <p
          role="alert"
          className="rounded border border-destructive/40 bg-destructive/10 p-2 text-xs text-destructive"
        >
          {error}
        </p>
      ) : null}

      {rows.length === 0 ? (
        <p className="text-xs text-muted-foreground">Nobody is a member yet.</p>
      ) : (
        <div className="max-h-[50vh] space-y-3 overflow-y-auto">
          {memberSections(rows).map((section) => (
            <section key={section.key} aria-label={section.title ?? "Members"}>
              {section.title ? (
                <h3 className="pb-0.5 text-xs text-muted-foreground">{section.title}</h3>
              ) : null}
              <ul>
                {section.rows.map((m) => (
                  <MemberRow
                    key={`${section.key}:${m.subject}`}
                    read={read}
                    member={m}
                    busy={busy}
                    onRole={onRole}
                    onRemove={onRemove}
                  />
                ))}
              </ul>
            </section>
          ))}
        </div>
      )}
    </div>
  );
}

export function MembersDialog({
  project,
  me,
  read,
  onClose,
  onRead,
  onChanged,
}: {
  project: { id: string; name: string };
  /** The address of the reader, for Join. */
  me: string;
  read: MembersRead;
  onClose: () => void;
  /** The members after a write, so the Share button shows them too. */
  onRead: (projectId: string, next: MembersRead) => void;
  /** The access of the reader may have changed: read the tree again. */
  onChanged: () => void;
}) {
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [leaving, setLeaving] = useState<ProjectMember | null>(null);
  const held = new Set(
    (read.rows ?? []).filter((r) => r.grant_id !== null).map((r) => r.subject.toLowerCase()),
  );

  const act = async (write: () => Promise<unknown>, own = false) => {
    setBusy(true);
    setError(null);
    try {
      await write();
      if (own) {
        onClose();
        onChanged();
        return;
      }
      onRead(project.id, await projectsApi.members(project.id));
      onChanged();
    } catch (e) {
      setError(e instanceof Error ? e.message : String(e));
    } finally {
      setBusy(false);
    }
  };
  const remove = (m: ProjectMember) =>
    void act(() => projectsApi.revokeAccess(project.id, m.grant_id as string), m.you);

  return (
    <>
      <Modal open onClose={onClose} title={`Share ${project.name}`} icon="Users" size="md">
        <MembersView
          read={read}
          busy={busy}
          error={error}
          search={(q) => searchDirectory(q, held)}
          onAudience={(next) =>
            void act(() =>
              next === "company"
                ? projectsApi.grantAccess(project.id, "org")
                : projectsApi.revokeAccess(project.id, read.open_here as string),
            )
          }
          onAdd={(subject, role) =>
            void act(() => projectsApi.grantAccess(project.id, subject, role))
          }
          onRole={(m, role) =>
            void act(() => projectsApi.grantAccess(project.id, m.subject, role))
          }
          onRemove={(m) => (canLeave(m) ? setLeaving(m) : remove(m))}
          onJoin={() => void act(() => projectsApi.grantAccess(project.id, me))}
        />
      </Modal>
      {leaving ? (
        <ConfirmDialog
          open
          title={leaveCopy(project.name).title}
          body={leaveCopy(project.name).body}
          confirmLabel="Leave"
          onCancel={() => setLeaving(null)}
          onConfirm={() => {
            const m = leaving;
            setLeaving(null);
            remove(m);
          }}
        />
      ) : null}
    </>
  );
}

export default MembersDialog;
