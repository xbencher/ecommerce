export type ToastTone = "neutral" | "success" | "error";

export interface ToastInput {
  readonly title: string;
  readonly description?: string;
  readonly tone?: ToastTone;
  /** Auto-dismiss delay. Errors default to staying until dismissed. */
  readonly durationMs?: number;
}

export interface Toast {
  readonly id: string;
  readonly title: string;
  readonly description: string | null;
  readonly tone: ToastTone;
  /** null = stays until the user dismisses it. */
  readonly durationMs: number | null;
}

export type ToastAction =
  | { readonly type: "add"; readonly toast: Toast }
  | { readonly type: "dismiss"; readonly id: string };

export const MAX_VISIBLE_TOASTS = 3;
export const DEFAULT_TOAST_DURATION_MS = 6000;
/** Below this, people cannot read the message before it disappears (WCAG 2.2.1). */
export const MIN_TOAST_DURATION_MS = 4000;

export function createToast(input: ToastInput, id: string): Toast {
  const tone = input.tone ?? "neutral";
  const requested = input.durationMs ?? (tone === "error" ? null : DEFAULT_TOAST_DURATION_MS);
  return {
    id,
    title: input.title,
    description: input.description ?? null,
    tone,
    durationMs: requested === null ? null : Math.max(requested, MIN_TOAST_DURATION_MS),
  };
}

export function toastReducer(state: readonly Toast[], action: ToastAction): readonly Toast[] {
  switch (action.type) {
    case "add":
      return [...state, action.toast].slice(-MAX_VISIBLE_TOASTS);
    case "dismiss":
      return state.filter((toast) => toast.id !== action.id);
  }
}
