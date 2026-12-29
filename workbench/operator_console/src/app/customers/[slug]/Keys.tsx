"use client";

// The API keys of the customer: their server shows one to us on each AI call.
// These are the customer's keys, and never our vendor secrets (§6B.2).

import { useRouter } from "next/navigation";
import { useState } from "react";

import { KEY_UNREADABLE, keyFrom } from "@/lib/customerForms";
import { formatDay, liveKeys, type KeyRow } from "@/lib/format";
import { REASON_MAX, typedReason } from "@/lib/reason";
import { send } from "@/lib/send";
import styles from "../../customers.module.css";
import KeyOnce from "../../KeyOnce";
import { IconButton } from "../../ui/Button";
import { Dialog } from "../../ui/Dialog";
import { Field } from "../../ui/Form";
import { Card } from "../../ui/Layout";
import { Stamp } from "../../ui/Stamp";
import { Toned } from "../../ui/Status";

export default function Keys({
  slug,
  keys,
  error,
  now,
}: {
  slug: string;
  keys: KeyRow[] | null;
  /** Why the list did not come. "Not known" is not "none": the reader can be
   *  here to revoke a key that leaked. */
  error: string | null;
  now: Date;
}) {
  const [adding, setAdding] = useState(false);
  const [revoking, setRevoking] = useState<KeyRow | null>(null);
  const live = liveKeys(keys ?? []);
  const revoked = (keys ?? []).length - live.length;
  return (
    <Card title="API keys" end={<IconButton icon="add" label="New API key" onClick={() => setAdding(true)} />}>
      <ul className={styles.lines}>
        {error && <li><Toned tone="warn">Not known. {error}</Toned></li>}
        {!error && live.length === 0 && <li><Toned tone="warn">None. They cannot use AI.</Toned></li>}
        {live.map((k) => (
          <li key={k.prefix}>
            <span data-tip={`Since ${formatDay(k.created_at, now)}`}>
              <span className={styles.slug}>{k.prefix}</span>
              {k.label && <small>{k.label}</small>}
              <small>
                <Stamp kind="org_key" id={k.prefix} />
              </small>
            </span>
            <IconButton icon="cancel" label={`Revoke ${k.prefix}`} danger onClick={() => setRevoking(k)} />
          </li>
        ))}
        {revoked > 0 && <li><Toned tone="muted">{revoked} revoked</Toned></li>}
      </ul>
      {adding && <NewKey slug={slug} onClose={() => setAdding(false)} />}
      {revoking && <RevokeKey slug={slug} k={revoking} last={live.length === 1} onClose={() => setRevoking(null)} />}
    </Card>
  );
}

function RevokeKey({ slug, k, last, onClose }: { slug: string; k: KeyRow; last: boolean; onClose: () => void }) {
  const [reason, setReason] = useState("");
  const router = useRouter();
  return (
    <Dialog
      title="Revoke the key?"
      target={k.label ? `${k.prefix}, ${k.label}` : k.prefix}
      line={last ? "Permanent. It is their last key, so AI stops." : "Permanent. A call with this key fails."}
      act={{
        label: "Revoke",
        icon: "cancel",
        danger: true,
        run: async () => {
          const r = await send("/api/operator/keys/revoke", "POST", { org_slug: slug, prefix: k.prefix, ...typedReason(reason) });
          if (!r.ok) return r.error;
          router.refresh();
          return null;
        },
      }}
      onClose={onClose}
    >
      <Field label="Reason" hint="Optional. The log keeps it." maxLength={REASON_MAX} value={reason} onChange={(e) => setReason(e.target.value)} />
    </Dialog>
  );
}

/** 🔴 The mint answer is the only place where the key exists. So the dialog
 *  stays open on it, Escape asks first, and the page reads again on close. */
function NewKey({ slug, onClose }: { slug: string; onClose: () => void }) {
  const [label, setLabel] = useState("");
  const [token, setToken] = useState<string | null>(null);
  const router = useRouter();
  if (token !== null) {
    return (
      <Dialog
        // A new dialog: it starts on its panel, so an Enter does nothing.
        key="made"
        title="New API key"
        target={slug}
        dirty
        closeLabel="I saved it"
        onClose={() => {
          onClose();
          router.refresh();
        }}
      >
        <KeyOnce token={token} />
      </Dialog>
    );
  }
  return (
    <Dialog
      title="New API key"
      target={slug}
      line="It shows once."
      act={{
        label: "Create",
        icon: "key",
        run: async () => {
          const body = { org_slug: slug, ...(label.trim() ? { label: label.trim() } : {}) };
          const r = await send("/api/operator/keys", "POST", body);
          if (!r.ok) return r.error;
          const key = keyFrom(r.body);
          if (!key) {
            router.refresh();
            return KEY_UNREADABLE;
          }
          setToken(key.token);
          return "stay";
        },
      }}
      onClose={onClose}
    >
      <Field label="Label" hint="Optional" value={label} onChange={(e) => setLabel(e.target.value)} />
    </Dialog>
  );
}
