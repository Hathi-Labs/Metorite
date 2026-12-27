"use client";

/**
 * The key panel of one service (INT-SHAPE rung 2, `integrations_console.md`
 * §3.12). A card of Browse and a row of Connected open the same panel. The
 * address holds it (`?service=`), so Back closes it and a reload keeps it.
 *
 * The body is `ApiSidePanel`. This file adds the frame and the Remove act. A
 * stored value never reaches the screen.
 */

import { useState } from "react";

import { EmptyState } from "@/components/EmptyState";
import { useViewMode } from "@/components/ViewModeProvider";
import Button from "@/components/ui/Button";
import ConfirmDialog from "@/components/ui/ConfirmDialog";
import Modal from "@/components/ui/Modal";
import { SkeletonRows } from "@/components/ui/Skeleton";
import { useToast } from "@/components/ui/Toast";
import { useCachedResource } from "@/lib/useCachedResource";

import * as api from "../lib/api";
import { disconnectCopy, rowLabel } from "../lib/connections";
import { useGrantRefusal } from "../lib/grantRefusal";
import { keysGate } from "../lib/honest";
import { KEY_SERVICES_KEY, getKeyServices, groupLabel } from "../lib/keyServices";
import { ApiSidePanel } from "./ApiKeysView";
import { CONNECTIONS_KEY, invalidateConnections } from "./ConnectionsView";

export default function KeyDrawer({
  service,
  canRead,
  canManage,
  onClose,
}: {
  service: string;
  canRead: boolean;
  canManage: boolean;
  onClose: () => void;
}) {
  const { isMobile } = useViewMode();
  const toast = useToast();
  const grantRefusal = useGrantRefusal();
  const services = useCachedResource(KEY_SERVICES_KEY, getKeyServices);
  const list = useCachedResource(canRead ? CONNECTIONS_KEY : null, api.getConnections);
  const [confirming, setConfirming] = useState(false);
  const [busy, setBusy] = useState(false);

  const entry = services.data?.find((s) => s.service === service) ?? null;
  const row = list.data?.find((r) => r.id === `key:${service}`) ?? null;
  const copy = row ? disconnectCopy(row) : null;

  async function remove() {
    if (!row) return;
    setBusy(true);
    try {
      await api.disconnect(row.id);
      toast.show({ key: "integrations-disconnect", variant: "success", title: `The key of ${rowLabel(row)} is removed.` });
      invalidateConnections();
      onClose();
    } catch (err) {
      toast.show({
        key: "integrations-disconnect",
        variant: "error",
        title: grantRefusal(err) ?? (err instanceof Error ? err.message : "The request failed."),
      });
    } finally {
      setBusy(false);
      setConfirming(false);
    }
  }

  return (
    <>
      <Modal
        open
        onClose={() => {
          if (!confirming) onClose();
        }}
        title={entry?.label ?? (row ? rowLabel(row) : "Service")}
        description={entry ? groupLabel(entry.category) : undefined}
        size="md"
        placement={isMobile ? "sheet" : "end"}
        closeLabel="Close service"
        className="h-full"
      >
        <div className="flex min-h-0 flex-1 flex-col overflow-y-auto">
          {entry ? (
            <ApiSidePanel
              key={entry.service}
              api={entry}
              gate={keysGate(canRead, canManage)}
              framed
              onClose={onClose}
              onRefresh={invalidateConnections}
            />
          ) : services.data === undefined && !services.error ? (
            <div role="status" aria-label="Loading the service" className="p-4">
              <SkeletonRows count={4} />
            </div>
          ) : services.error && services.data === undefined ? (
            <EmptyState icon="AlertCircle" message={services.error} action={{ label: "Try again", onClick: () => void services.refresh() }} />
          ) : row ? (
            <p className="break-words p-5 text-sm text-muted-foreground">
              Stored settings: {(row.detail?.key_names ?? "").trim() || "none"}.
            </p>
          ) : (
            <EmptyState icon="KeyRound" message="This service is not available for you." />
          )}
          {row && canManage && row.can_disconnect ? (
            <div className="border-t border-border p-5">
              <Button variant="destructive" size="sm" icon="Unplug" loading={busy} onClick={() => setConfirming(true)}>
                Remove key
              </Button>
            </div>
          ) : null}
        </div>
      </Modal>
      {copy ? (
        <ConfirmDialog
          open={confirming}
          title={copy.title}
          body={copy.body}
          confirmLabel={copy.confirmLabel}
          confirmVariant="destructive"
          busy={busy}
          onConfirm={remove}
          onCancel={() => {
            if (!busy) setConfirming(false);
          }}
        />
      ) : null}
    </>
  );
}
