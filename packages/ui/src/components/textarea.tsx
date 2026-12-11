import { useId, type ReactNode, type TextareaHTMLAttributes } from "react";

import { cx } from "../lib/cx.ts";
import { describedBy, fieldClassName } from "./field.ts";
import { FieldMessages } from "./field-messages.tsx";

export interface TextareaProps extends Omit<
  TextareaHTMLAttributes<HTMLTextAreaElement>,
  "className" | "id"
> {
  readonly label: string;
  readonly hint?: string;
  readonly error?: string;
  readonly className?: string;
}

/** Multi-line text with the same label/hint/error wiring as Input. */
export function Textarea({
  label,
  hint,
  error,
  className,
  rows = 6,
  ...rest
}: TextareaProps): ReactNode {
  const id = useId();
  const ids = { hintId: `${id}-hint`, errorId: `${id}-error` };
  return (
    <div className={cx("flex flex-col gap-2", className)}>
      <label htmlFor={id} className="label-caps text-fg-muted">
        {label}
      </label>
      <textarea
        {...rest}
        id={id}
        rows={rows}
        aria-invalid={error === undefined ? undefined : true}
        aria-describedby={describedBy(ids, hint, error)}
        className={cx(fieldClassName, "resize-y py-3 leading-relaxed")}
      />
      <FieldMessages hint={hint} error={error} {...ids} />
    </div>
  );
}
