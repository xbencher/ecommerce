import { useId, type InputHTMLAttributes, type ReactNode } from "react";

import { cx } from "../lib/cx.ts";

export interface CheckboxProps extends Omit<
  InputHTMLAttributes<HTMLInputElement>,
  "className" | "id" | "type"
> {
  readonly label: string;
  readonly hint?: string;
  readonly className?: string;
}

/** Native checkbox with a 44px-tall clickable label row. */
export function Checkbox({ label, hint, className, ...rest }: CheckboxProps): ReactNode {
  const id = useId();
  const hintId = `${id}-hint`;
  return (
    <div className={cx("flex flex-col gap-1", className)}>
      <label htmlFor={id} className="flex min-h-11 cursor-pointer items-center gap-3">
        <input
          {...rest}
          id={id}
          type="checkbox"
          aria-describedby={hint === undefined ? undefined : hintId}
          className="size-5 shrink-0 cursor-pointer accent-fg disabled:cursor-not-allowed"
        />
        <span>{label}</span>
      </label>
      {hint === undefined ? null : (
        <p id={hintId} className="pl-8 text-sm text-fg-muted">
          {hint}
        </p>
      )}
    </div>
  );
}
