"use client";

// Add or replace the key of a vendor.
//
// 🔴 A key goes up once and never comes back. The box is a password box that
// no browser fills, it never turns into text, and it is empty again after a
// save. The page unmounts it on close, so a key does not stay in the DOM.

import { useRouter } from "next/navigation";
import { useState } from "react";

import type { ProviderAccount } from "@/lib/contract";
import { guideFor } from "@/lib/providerGuides";
import { identityLabel, wouldRotate } from "@/lib/providers";
import { send } from "@/lib/send";
import { Dialog } from "../../ui/Dialog";
import { Field, SelectField } from "../../ui/Form";
import s from "../ai.module.css";

/** ⚠️ The first character is what makes it safe. The Console takes a vendor id
 *  that starts with a letter or a digit, so no vendor can have this one. */
const OTHER = "_other";

export default function VendorKey({
  vendor,
  rest,
  accounts,
  onClose,
}: {
  /** The vendor of the row, or null to choose one. */
  vendor: string | null;
  /** The vendors that the table does not show. */
  rest: string[];
  accounts: ProviderAccount[];
  onClose: () => void;
}) {
  const router = useRouter();
  const [picked, setPicked] = useState(vendor ?? "");
  const [other, setOther] = useState("");
  const [secret, setSecret] = useState("");
  const [label, setLabel] = useState("");
  const [apiBase, setApiBase] = useState("");
  const [org, setOrg] = useState("");

  const provider = (picked === OTHER ? other : picked).trim();
  const guide = guideFor(provider);
  // The write that installs also retires the live key, in one step.
  const replaces = wouldRotate(accounts, provider, org.trim() || null);

  /** 🔴 A key belongs to one vendor. Without this, a second choice sends the
   *  key of the first vendor to the address of another one. */
  function clear() {
    setSecret("");
    setLabel("");
    setApiBase("");
  }

  async function save(): Promise<string | null> {
    const r = await send("/api/operator/providers", "POST", {
      provider,
      secret,
      api_base: apiBase.trim() || null,
      label: label.trim() || null,
      org_slug: org.trim() || null,
    });
    if (!r.ok) return r.error;
    setSecret("");
    router.refresh();
    return null;
  }

  return (
    <Dialog
      title={vendor === null ? "New vendor" : replaces ? "Replace key" : "Add key"}
      target={vendor === null ? undefined : identityLabel(vendor)}
      line={replaces ? "The old key stops when this one saves." : undefined}
      act={{
        label: replaces ? "Replace" : "Add",
        icon: replaces ? "key" : "add",
        blocked: !provider ? "Choose a vendor" : !secret ? "Paste a key" : null,
        run: save,
      }}
      onClose={onClose}
    >
      {vendor === null && (
        <SelectField
          label="Vendor"
          value={picked}
          onChange={(e) => {
            setPicked(e.target.value);
            clear();
          }}
        >
          <option value="">Choose</option>
          {[...rest]
            .sort((a, b) => identityLabel(a).localeCompare(identityLabel(b)))
            .map((p) => (
              <option key={p} value={p}>
                {identityLabel(p)}
              </option>
            ))}
          <option value={OTHER}>Other</option>
        </SelectField>
      )}
      {picked === OTHER && (
        <Field
          label="Vendor id"
          hint="The first part of its model ids"
          placeholder="openai"
          autoComplete="off"
          spellCheck={false}
          value={other}
          onChange={(e) => {
            setOther(e.target.value);
            clear();
          }}
        />
      )}
      {guide && (
        <div>
          <p className={s.links}>
            <a href={guide.setupUrl} target="_blank" rel="noreferrer">
              Get a key
            </a>
            {guide.docsUrl && (
              <a href={guide.docsUrl} target="_blank" rel="noreferrer">
                Models
              </a>
            )}
          </p>
          <details className={s.more}>
            <summary>Steps</summary>
            <ol>
              {guide.steps.map((x) => (
                <li key={x}>{x}</li>
              ))}
            </ol>
          </details>
        </div>
      )}
      <Field
        label="API key"
        type="password"
        autoComplete="new-password"
        spellCheck={false}
        placeholder={guide?.keyLooksLike}
        value={secret}
        onChange={(e) => setSecret(e.target.value)}
      />
      <details className={s.more}>
        <summary>More</summary>
        <div className={s.part}>
          <Field label="Label" value={label} onChange={(e) => setLabel(e.target.value)} />
          <Field label="API address" placeholder="The vendor's own" value={apiBase} onChange={(e) => setApiBase(e.target.value)} />
          <Field label="One customer" placeholder="Every customer" autoComplete="off" value={org} onChange={(e) => setOrg(e.target.value)} />
        </div>
      </details>
    </Dialog>
  );
}
