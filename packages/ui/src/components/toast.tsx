"use client";

import {
  createContext,
  useCallback,
  useContext,
  useEffect,
  useMemo,
  useReducer,
  useRef,
  useState,
  type ReactNode,
} from "react";

import { cx } from "../lib/cx.ts";
import {
  createToast,
  toastReducer,
  type Toast,
  type ToastInput,
  type ToastTone,
} from "./toast-state.ts";

export interface ToastApi {
  /** Shows a toast and returns its id. */
  readonly show: (input: ToastInput) => string;
  readonly dismiss: (id: string) => void;
}

const ToastContext = createContext<ToastApi | null>(null);

export function useToast(): ToastApi {
  const api = useContext(ToastContext);
  if (api === null) {
    throw new Error("useToast() must be used inside <ToastProvider>");
  }
  return api;
}

const toneClasses: Record<ToastTone, string> = {
  neutral: "border-border-strong",
  success: "border-success",
  error: "border-error",
};

const toneTitleClasses: Record<ToastTone, string> = {
  neutral: "text-fg",
  success: "text-success",
  error: "text-error",
};

function ToastItem({
  toast,
  onDismiss,
}: {
  readonly toast: Toast;
  readonly onDismiss: (id: string) => void;
}): ReactNode {
  // Hover or focus pauses auto-dismiss so the message can be read (WCAG 2.2.1). Native
  // listeners: the item is not interactive, it only observes pointer and focus.
  const [paused, setPaused] = useState(false);
  const itemRef = useRef<HTMLLIElement>(null);

  useEffect(() => {
    const item = itemRef.current;
    if (item === null) {
      return undefined;
    }
    const pause = (): void => {
      setPaused(true);
    };
    const resume = (event: Event): void => {
      // Stay paused while focus moves between elements inside the toast.
      if (
        event instanceof FocusEvent &&
        event.relatedTarget instanceof Node &&
        item.contains(event.relatedTarget)
      ) {
        return;
      }
      setPaused(false);
    };
    item.addEventListener("pointerenter", pause);
    item.addEventListener("pointerleave", resume);
    item.addEventListener("focusin", pause);
    item.addEventListener("focusout", resume);
    return () => {
      item.removeEventListener("pointerenter", pause);
      item.removeEventListener("pointerleave", resume);
      item.removeEventListener("focusin", pause);
      item.removeEventListener("focusout", resume);
    };
  }, []);

  useEffect(() => {
    if (toast.durationMs === null || paused) {
      return undefined;
    }
    const timer = setTimeout(() => {
      onDismiss(toast.id);
    }, toast.durationMs);
    return () => {
      clearTimeout(timer);
    };
  }, [toast.durationMs, toast.id, paused, onDismiss]);

  return (
    <li
      ref={itemRef}
      className={cx(
        "pointer-events-auto flex w-full items-start gap-4 border-l-2 bg-surface-raised p-4 shadow-lg shadow-black/10 motion-safe:animate-[ui-toast-in_var(--duration-base)_var(--ease-standard)]",
        toneClasses[toast.tone],
      )}
    >
      <div className="flex flex-1 flex-col gap-1">
        <p className={cx("text-sm font-medium", toneTitleClasses[toast.tone])}>{toast.title}</p>
        {toast.description === null ? null : (
          <p className="text-sm text-fg-muted">{toast.description}</p>
        )}
      </div>
      <button
        type="button"
        onClick={() => {
          onDismiss(toast.id);
        }}
        aria-label={`Dismiss: ${toast.title}`}
        className="-m-3 flex size-11 shrink-0 cursor-pointer items-center justify-center text-fg"
      >
        <svg aria-hidden="true" viewBox="0 0 16 16" className="size-3">
          <path d="M3 3l10 10M13 3L3 13" stroke="currentColor" strokeWidth="1.25" />
        </svg>
      </button>
    </li>
  );
}

export function ToastProvider({ children }: { readonly children: ReactNode }): ReactNode {
  const [toasts, dispatch] = useReducer(toastReducer, []);
  const counter = useRef(0);

  const dismiss = useCallback((id: string): void => {
    dispatch({ type: "dismiss", id });
  }, []);

  const show = useCallback((input: ToastInput): string => {
    counter.current += 1;
    const id = `toast-${String(counter.current)}`;
    dispatch({ type: "add", toast: createToast(input, id) });
    return id;
  }, []);

  const api = useMemo<ToastApi>(() => ({ show, dismiss }), [show, dismiss]);

  return (
    <ToastContext value={api}>
      {children}
      {/* The live list exists before any toast is added, so screen readers announce additions. */}
      <section
        aria-label="Notifications"
        className="pointer-events-none fixed inset-x-4 bottom-4 z-50 sm:inset-x-auto sm:right-6 sm:bottom-6 sm:w-96"
      >
        <ol aria-live="polite" aria-relevant="additions" className="flex flex-col gap-3">
          {toasts.map((toast) => (
            <ToastItem key={toast.id} toast={toast} onDismiss={dismiss} />
          ))}
        </ol>
      </section>
    </ToastContext>
  );
}
