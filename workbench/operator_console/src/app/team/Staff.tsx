"use client";

// Our staff and their roles. Every act asks first, in a dialog that names the
// person. The Console decides on each one, and its refusal shows word for word.

import { useRouter } from "next/navigation";
import { useState, type ReactNode } from "react";

import { REASON_MAX, typedReason } from "@/lib/reason";
import { send, type Sent } from "@/lib/send";
import {
  ROLE_SAYS,
  addBlocked,
  capital,
  filterStaff,
  roleChoices,
  staffRefusal,
  staffState,
  type StaffRow,
} from "@/lib/staffList";
import { Acts, Button, IconButton } from "../ui/Button";
import { Dialog } from "../ui/Dialog";
import { Field, Filter, SelectField } from "../ui/Form";
import { Bar } from "../ui/Layout";
import { Stamp } from "../ui/Stamp";
import { Status } from "../ui/Status";
import { Cell, Name, Row, Table } from "../ui/Table";

const COLS = [
  { label: "Person" },
  { label: "Role" },
  { label: "State" },
  { label: "Sessions", num: true, tip: "Signed in now" },
  { label: "Changed by" },
  { label: "Acts", quiet: true, num: true },
];

type Open = { act: "add" } | { act: "role" | "deactivate" | "reactivate"; row: StaffRow };

function RoleField({ value, held = value, onChange }: { value: string; held?: string; onChange: (v: string) => void }) {
  return (
    <SelectField label="Role" value={value} hint={ROLE_SAYS[value]} onChange={(e) => onChange(e.target.value)}>
      {roleChoices(held).map((r) => (
        <option key={r} value={r}>
          {capital(r)}
        </option>
      ))}
    </SelectField>
  );
}

export default function Staff({ rows }: { rows: StaffRow[] }) {
  const router = useRouter();
  const [query, setQuery] = useState("");
  const [open, setOpen] = useState<Open | null>(null);
  const close = () => setOpen(null);

  // Read the list again, and not only this row: a deactivation also ends the
  // sessions of the person, and an old count would lie about access.
  const done = (got: Sent<unknown>): string | null => {
    if (!got.ok) return staffRefusal(got.status, got.error);
    router.refresh();
    return null;
  };
  const shown = filterStaff(rows, query);

  return (
    <>
      <Bar>
        <Filter label="Filter staff" value={query} onChange={setQuery} />
        <Button kind="main" icon="add" end onClick={() => setOpen({ act: "add" })}>
          Staff
        </Button>
      </Bar>
      <Table label="Staff" cols={COLS} empty={shown.length > 0 ? null : rows.length > 0 ? "No match" : "No staff yet"}>
        {shown.map((r) => {
          const state = staffState(r);
          return (
            <Row key={r.id}>
              <Cell>
                <Name>{r.email}</Name>
              </Cell>
              <Cell>{capital(r.role)}</Cell>
              <Cell tip={state.tip}>
                <Status tone={state.tone}>{state.text}</Status>
              </Cell>
              <Cell num>{r.live_sessions}</Cell>
              <Cell>
                <Stamp kind="operator" id={r.email} short />
              </Cell>
              <Cell num>
                {/* A row that is not active is sealed. Its one act opens it again. */}
                {r.status !== "active" ? (
                  <Acts>
                    <IconButton icon="resume" label={`Reactivate, ${r.email}`} onClick={() => setOpen({ act: "reactivate", row: r })} />
                  </Acts>
                ) : (
                  <Acts>
                    <IconButton icon="edit" label={`Change role, ${r.email}`} onClick={() => setOpen({ act: "role", row: r })} />
                    <IconButton
                      icon="cancel"
                      danger
                      label={`Deactivate, ${r.email}`}
                      onClick={() => setOpen({ act: "deactivate", row: r })}
                    />
                  </Acts>
                )}
              </Cell>
            </Row>
          );
        })}
      </Table>
      {open?.act === "add" && <Add rows={rows} done={done} onClose={close} />}
      {open?.act === "role" && <ChangeRole row={open.row} done={done} onClose={close} />}
      {open?.act === "deactivate" && <Deactivate row={open.row} done={done} onClose={close} />}
      {open?.act === "reactivate" && <Reactivate row={open.row} done={done} onClose={close} />}
    </>
  );
}

export type Form = { done: (got: Sent<unknown>) => string | null; onClose: () => void };

export function Add({
  rows,
  done,
  onClose,
  title = "Add staff",
  line = "No mail is sent. Tell them to sign in.",
  pick,
}: Form & {
  rows: StaffRow[];
  title?: string;
  line?: string;
  /** Another control for the role, such as the one with four choices. */
  pick?: (role: string, set: (v: string) => void) => ReactNode;
}) {
  const [email, setEmail] = useState("");
  const [role, setRole] = useState<string>("viewer");
  return (
    <Dialog
      title={title}
      line={line}
      act={{
        label: "Add",
        icon: "add",
        blocked: addBlocked(rows, email),
        run: async () => done(await send("/api/operator/operators", "POST", { email: email.trim(), role })),
      }}
      onClose={onClose}
    >
      <Field
        label="Work email"
        type="email"
        required
        autoComplete="off"
        value={email}
        onChange={(e) => setEmail(e.target.value)}
      />
      {pick ? pick(role, setRole) : <RoleField value={role} onChange={setRole} />}
    </Dialog>
  );
}

export function ReasonField({ value, onChange }: { value: string; onChange: (v: string) => void }) {
  return (
    <Field label="Reason" hint="Optional. The log keeps it." maxLength={REASON_MAX} value={value} onChange={(e) => onChange(e.target.value)} />
  );
}

/** ⚠️ A PATCH, and not the DELETE of the Console: a DELETE has no body to hold
 *  the reason, and a reason in the address would land in each access log. */
export function Deactivate({ row, done, onClose, word = "Deactivate" }: Form & { row: StaffRow; word?: string }) {
  const [reason, setReason] = useState("");
  return (
    <Dialog
      title={`${word}?`}
      target={row.email}
      line="Signs them out now. The history stays."
      act={{
        label: word,
        icon: "cancel",
        danger: true,
        run: async () =>
          done(await send(`/api/operator/operators/${row.id}`, "PATCH", { status: "deactivated", ...typedReason(reason) })),
      }}
      onClose={onClose}
    >
      <ReasonField value={reason} onChange={setReason} />
    </Dialog>
  );
}

export function Reactivate({ row, done, onClose, word = "Reactivate" }: Form & { row: StaffRow; word?: string }) {
  const [reason, setReason] = useState("");
  return (
    <Dialog
      title={`${word}?`}
      target={row.email}
      line={`Only for the same person. They can sign in again, as ${capital(row.role)}.`}
      act={{
        label: word,
        icon: "resume",
        run: async () =>
          done(await send(`/api/operator/operators/${row.id}`, "PATCH", { status: "active", ...typedReason(reason) })),
      }}
      onClose={onClose}
    >
      <ReasonField value={reason} onChange={setReason} />
    </Dialog>
  );
}

function ChangeRole({ row, done, onClose }: Form & { row: StaffRow }) {
  const [role, setRole] = useState(row.role);
  const [reason, setReason] = useState("");
  return (
    <Dialog
      title="Change role"
      target={row.email}
      act={{
        label: "Save",
        blocked: role === row.role ? "No change" : null,
        run: async () => done(await send(`/api/operator/operators/${row.id}`, "PATCH", { role, ...typedReason(reason) })),
      }}
      onClose={onClose}
    >
      <RoleField value={role} held={row.role} onChange={setRole} />
      <ReasonField value={reason} onChange={setReason} />
    </Dialog>
  );
}
