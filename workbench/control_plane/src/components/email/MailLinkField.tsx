"use client";

/**
 * The link field of the email card (task 5536, task 5909): an address and two
 * buttons, in the card, never a browser dialog. The text box and the rich
 * editor both use it.
 */

import { useState } from "react";

import Button from "@/components/ui/Button";
import { Input } from "@/components/ui/Input";
import { linkAddress } from "@/lib/mailBody";

export const LINK_REFUSED = "A link in an email needs an https address, an email address or a tel number.";

export default function MailLinkField({
  onAdd,
  onCancel,
}: {
  /** Gets the address of the link. Returns a sentence when it refuses it, or null. */
  onAdd: (href: string) => string | null;
  onCancel: () => void;
}) {
  const [address, setAddress] = useState("");
  const [error, setError] = useState("");
  const add = () => {
    const href = linkAddress(address);
    setError(href ? (onAdd(href) ?? "") : LINK_REFUSED);
  };
  return (
    <div className="space-y-1" data-mail-link="">
      <div className="flex items-center gap-1.5">
        <Input
          inputSize="sm"
          aria-label="Link address"
          placeholder="https://… or name@company.com"
          value={address}
          autoFocus
          onChange={(e) => setAddress(e.target.value)}
          onKeyDown={(e) => {
            if (e.key === "Enter") {
              e.preventDefault();
              add();
            } else if (e.key === "Escape") {
              e.preventDefault();
              onCancel();
            }
          }}
          className="min-w-0 flex-1"
        />
        <Button size="sm" variant="secondary" onClick={add}>Add link</Button>
        <Button size="sm" variant="text" onClick={onCancel}>Cancel</Button>
      </div>
      {error && <p className="text-[11px] text-destructive" role="alert">{error}</p>}
    </div>
  );
}
