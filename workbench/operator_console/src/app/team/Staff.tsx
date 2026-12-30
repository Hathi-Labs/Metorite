"use client";

// Our staff and their roles. Every act asks first, in a dialog that names the
// person. The Console decides on each one, and its refusal shows word for word.

import { useRouter } from "next/navigation";
import { useState } from "react";

import { REASON_MAX, typedReason } from "@/lib/reason";
import { send, type Sent } from "@/lib/send";
import {
  ROLE_SAYS,
  addBlocked,
  capital,
  filterStaff,
  mayReset,
  resetRefusal,
  roleChoices,
  showsPasskeys,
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

type Open = { act: "add" } | { act: "role" | "deactivate" | "reset"; row: StaffRow };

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

export default function Staff({ rows, me }: { rows: StaffRow[]; me?: string | null }) {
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
  const keys = showsPasskeys(rows);

  return (
    <>
      <Bar>
        <Filter label="Filter staff" value={query} onChange={setQuery} />
        <Button kind="main" icon="add" end onClick={() => setOpen({ act: "add" })}>
          Staff
        </Button>
      </Bar>
      <Table label="Staff" cols={keys ? withPasskeys(COLS) : COLS} empty={shown.length > 0 ? null : rows.length > 0 ? "No match" : "No staff yet"}>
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
              {keys && <Cell num>{r.passkeys}</Cell>}
              <Cell num>{r.live_sessions}</Cell>
              <Cell>
                <Stamp kind="operator" id={r.email} short />
              </Cell>
              <Cell num>
                {/* A row that is not active is sealed. It has no act. */}
                {r.status === "active" && (
                  <Acts>
                    <IconButton icon="edit" label={`Change role, ${r.email}`} onClick={() => setOpen({ act: "role", row: r })} />
                    {mayReset(r, me) && <ResetButton row={r} onClick={() => setOpen({ act: "reset", row: r })} />}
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
      {open?.act === "reset" && <ResetPasskeys row={open.row} done={done} onClose={close} />}
    </>
  );
}

/** The number of passkeys goes after the state. */
const withPasskeys = <C extends { label: string }>(cols: C[]) => {
  const at = cols.findIndex((c) => c.label === "State") + 1;
  return [...cols.slice(0, at), { label: "Passkeys", num: true, tip: "How many this person can sign in with" }, ...cols.slice(at)];
};

const ResetButton = ({ row, onClick }: { row: StaffRow; onClick: () => void }) => (
  <IconButton icon="key" label={`Reset passkeys, ${row.email}`} onClick={onClick} />
);

type Form = { done: (got: Sent<unknown>) => string | null; onClose: () => void };

function Add({ rows, done, onClose }: Form & { rows: StaffRow[] }) {
  const [email, setEmail] = useState("");
  const [role, setRole] = useState<string>("viewer");
  return (
    <Dialog
      title="Add staff"
      line="No mail is sent. Tell them to sign in."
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
      <RoleField value={role} onChange={setRole} />
    </Dialog>
  );
}

function ReasonField({ value, onChange }: { value: string; onChange: (v: string) => void }) {
  return (
    <Field label="Reason" hint="Optional. The log keeps it." maxLength={REASON_MAX} value={value} onChange={(e) => onChange(e.target.value)} />
  );
}

/** ⚠️ A PATCH, and not the DELETE of the Console: a DELETE has no body to hold
 *  the reason, and a reason in the address would land in each access log. */
function Deactivate({ row, done, onClose }: Form & { row: StaffRow }) {
  const [reason, setReason] = useState("");
  return (
    <Dialog
      title="Deactivate?"
      target={row.email}
      line="Signs them out now. This page cannot undo it."
      act={{
        label: "Deactivate",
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

/** For a person who lost the device. The reason is necessary here: the act opens the
 *  account to who reads the mail of that address. */
function ResetPasskeys({ row, done, onClose }: Form & { row: StaffRow }) {
  const [reason, setReason] = useState("");
  return (
    <Dialog
      title="Reset passkeys?"
      target={row.email}
      line="Signs them out now. A code by mail sets up a new one."
      act={{
        label: "Reset passkeys",
        icon: "key",
        danger: true,
        blocked: reason.trim() ? null : "Give a reason",
        run: async () => {
          const got = await send(`/api/operator/operators/${row.id}/passkeys/reset`, "POST", { reason: reason.trim() });
          return got.ok ? done(got) : resetRefusal(got.status, got.error);
        },
      }}
      onClose={onClose}
    >
      <Field
        label="Reason"
        hint="Speak to the person first. The log keeps the reason."
        required
        maxLength={REASON_MAX}
        value={reason}
        onChange={(e) => setReason(e.target.value)}
      />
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
