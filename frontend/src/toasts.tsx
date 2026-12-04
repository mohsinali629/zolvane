/**
 * Toast notifications (Phase 3).
 *
 * Toasts are one-shot *effects* sent by the server alongside a tree reply
 * (see `Page.toast` in Python). The app shell collects them here; the
 * region is an `aria-live` region so screen readers announce arrivals,
 * and every toast can be dismissed manually (the shell also auto-dismisses
 * after a few seconds).
 *
 * Politeness (Phase 6): info/success toasts are `role="status"` (polite —
 * announced when the screen reader is idle). Error toasts are
 * `role="alert"`, which carries an implicit `aria-live="assertive"`:
 * failures interrupt, because acting on them usually matters more than
 * whatever is being read.
 */

import type { ToastEffect } from "./types";

export interface ToastItem extends ToastEffect {
  /** Client-side identity for list keys and dismissal. */
  id: number;
}

export function ToastRegion({
  toasts,
  dismiss,
}: {
  toasts: ToastItem[];
  dismiss: (id: number) => void;
}) {
  return (
    <div className="zv-toast-region" aria-live="polite">
      {toasts.map((toast) => (
        <div
          key={toast.id}
          className={`zv-toast zv-toast-${toast.variant}`}
          role={toast.variant === "error" ? "alert" : "status"}
        >
          <span className="zv-toast-message">{toast.message}</span>
          <button
            type="button"
            className="zv-toast-dismiss"
            aria-label="Dismiss notification"
            onClick={() => dismiss(toast.id)}
          >
            ×
          </button>
        </div>
      ))}
    </div>
  );
}
