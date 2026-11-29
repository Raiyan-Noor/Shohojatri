"use client";

import type { LucideIcon } from "lucide-react";

import { Button } from "@/components/ui/button";
import { Sheet } from "@/components/ui/sheet";

/** "Are you sure?" as a bottom sheet, matching the care-team remove flow.
 *
 *  A sheet rather than `window.confirm` so it is styled, translated and keyboard-trapped like
 *  the rest of the app — and because a native dialog blocks everything around it. */
export function ConfirmSheet({
  title,
  body,
  confirmLabel,
  cancelLabel,
  icon,
  danger = false,
  busy = false,
  error,
  onConfirm,
  onClose,
}: {
  title: string;
  body?: string;
  confirmLabel: string;
  cancelLabel: string;
  icon?: LucideIcon;
  danger?: boolean;
  busy?: boolean;
  error?: string;
  onConfirm: () => void;
  onClose: () => void;
}) {
  return (
    <Sheet
      open
      title={title}
      onClose={onClose}
      closeLabel={cancelLabel}
      footer={
        <>
          <Button
            block
            variant={danger ? "danger" : "primary"}
            icon={icon}
            loading={busy}
            onClick={onConfirm}
          >
            {confirmLabel}
          </Button>
          <Button block variant="ghost" onClick={onClose}>
            {cancelLabel}
          </Button>
        </>
      }
    >
      <div className="flex flex-col gap-3">
        {body && <p className="m-0 text-body text-text-2">{body}</p>}
        {error && (
          <p role="alert" className="m-0 rounded-md bg-danger-bg px-4 py-3 text-[15px] text-danger">
            {error}
          </p>
        )}
      </div>
    </Sheet>
  );
}
