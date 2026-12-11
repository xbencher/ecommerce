"use client";

import { useEffect, useId, useRef, type ReactNode } from "react";

import { cx } from "../lib/cx.ts";

export type ModalPlacement = "center" | "right" | "left" | "bottom";

export interface ModalProps {
  readonly open: boolean;
  /** Called on Escape, the close button, or when the dialog is closed programmatically. */
  readonly onClose: () => void;
  readonly title: string;
  readonly description?: string;
  readonly children?: ReactNode;
  /** Action row, e.g. Cancel / Confirm buttons. */
  readonly footer?: ReactNode;
  readonly closeLabel?: string;
}

interface ModalSurfaceProps extends ModalProps {
  readonly placement: ModalPlacement;
}

/**
 * Shared native-<dialog> surface. showModal() gives a real focus trap, inert background,
 * Escape-to-close and focus return to the trigger, with no extra JavaScript dependency.
 */
function ModalSurface({
  open,
  onClose,
  title,
  description,
  children,
  footer,
  closeLabel = "Close",
  placement,
}: ModalSurfaceProps): ReactNode {
  const ref = useRef<HTMLDialogElement>(null);
  const titleId = useId();
  const descriptionId = useId();

  useEffect(() => {
    const dialog = ref.current;
    if (dialog === null) {
      return;
    }
    if (open && !dialog.open) {
      dialog.showModal();
    } else if (!open && dialog.open) {
      dialog.close();
    }
  }, [open]);

  return (
    <dialog
      ref={ref}
      className="ui-modal"
      data-placement={placement}
      aria-labelledby={titleId}
      aria-describedby={description === undefined ? undefined : descriptionId}
      onClose={onClose}
    >
      <div className={cx("flex flex-col gap-6 p-6 sm:p-8", placement !== "center" && "h-full")}>
        <header className="flex items-start justify-between gap-4">
          <div className="flex flex-col gap-2">
            <h2 id={titleId} className="text-2xl">
              {title}
            </h2>
            {description === undefined ? null : (
              <p id={descriptionId} className="text-sm text-fg-muted">
                {description}
              </p>
            )}
          </div>
          <button
            type="button"
            onClick={onClose}
            aria-label={closeLabel}
            className="-m-2 flex size-11 shrink-0 cursor-pointer items-center justify-center text-fg"
          >
            <svg aria-hidden="true" viewBox="0 0 16 16" className="size-4">
              <path d="M3 3l10 10M13 3L3 13" stroke="currentColor" strokeWidth="1.25" />
            </svg>
          </button>
        </header>
        <div className={cx(placement !== "center" && "flex-1 overflow-y-auto")}>{children}</div>
        {footer === undefined ? null : (
          <footer className="flex flex-wrap justify-end gap-3">{footer}</footer>
        )}
      </div>
    </dialog>
  );
}

/** Centred modal dialog for confirmations and short forms. */
export function Dialog(props: ModalProps): ReactNode {
  return <ModalSurface {...props} placement="center" />;
}

export type DrawerSide = "right" | "left" | "bottom";

export interface DrawerProps extends ModalProps {
  readonly side?: DrawerSide;
}

/** Edge-anchored panel: cart, filters, navigation. Same accessibility as Dialog. */
export function Drawer({ side = "right", ...props }: DrawerProps): ReactNode {
  return <ModalSurface {...props} placement={side} />;
}
