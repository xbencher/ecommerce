import { useId, type InputHTMLAttributes, type ReactNode } from "react";

import { cx } from "../lib/cx.ts";
import { describedBy, fieldClassName } from "./field.ts";
import { FieldMessages } from "./field-messages.tsx";

export type InputType =
  "text" | "email" | "password" | "search" | "tel" | "url" | "number" | "date" | "datetime-local";

export interface InputProps extends Omit<
  InputHTMLAttributes<HTMLInputElement>,
  "className" | "id" | "type"
> {
  /** Visible label; required so every field has an accessible name. */
  readonly label: string;
  readonly type?: InputType;
  readonly hint?: string;
  /** Error message; marks the field invalid and is announced via aria-describedby. */
  readonly error?: string;
  readonly className?: string;
}

export function Input({
  label,
  type = "text",
  hint,
  error,
  className,
  ...rest
}: InputProps): ReactNode {
  const id = useId();
  const ids = { hintId: `${id}-hint`, errorId: `${id}-error` };
  return (
    <div className={cx("flex flex-col gap-2", className)}>
      <label htmlFor={id} className="label-caps text-fg-muted">
        {label}
      </label>
      <input
        {...rest}
        id={id}
        type={type}
        aria-invalid={error === undefined ? undefined : true}
        aria-describedby={describedBy(ids, hint, error)}
        className={fieldClassName}
      />
      <FieldMessages hint={hint} error={error} {...ids} />
    </div>
  );
}
