import { useId, type ReactNode, type SelectHTMLAttributes } from "react";

import { cx } from "../lib/cx.ts";
import { describedBy, fieldClassName } from "./field.ts";
import { FieldMessages } from "./field-messages.tsx";

export interface SelectOption {
  readonly value: string;
  readonly label: string;
  readonly disabled?: boolean;
}

export interface SelectProps extends Omit<
  SelectHTMLAttributes<HTMLSelectElement>,
  "className" | "id" | "children" | "multiple"
> {
  readonly label: string;
  readonly options: readonly SelectOption[];
  /** Optional first, empty option, e.g. "Choose a size". */
  readonly placeholder?: string;
  readonly hint?: string;
  readonly error?: string;
  readonly className?: string;
}

/** Native <select>: full keyboard, screen-reader and mobile picker support with zero JS. */
export function Select({
  label,
  options,
  placeholder,
  hint,
  error,
  className,
  ...rest
}: SelectProps): ReactNode {
  const id = useId();
  const ids = { hintId: `${id}-hint`, errorId: `${id}-error` };
  return (
    <div className={cx("flex flex-col gap-2", className)}>
      <label htmlFor={id} className="label-caps text-fg-muted">
        {label}
      </label>
      <div className="relative">
        <select
          {...rest}
          id={id}
          aria-invalid={error === undefined ? undefined : true}
          aria-describedby={describedBy(ids, hint, error)}
          className={cx(fieldClassName, "cursor-pointer appearance-none pr-12")}
        >
          {placeholder === undefined ? null : <option value="">{placeholder}</option>}
          {options.map((option) => (
            <option key={option.value} value={option.value} disabled={option.disabled}>
              {option.label}
            </option>
          ))}
        </select>
        <svg
          aria-hidden="true"
          viewBox="0 0 16 16"
          className="pointer-events-none absolute top-1/2 right-4 size-4 -translate-y-1/2 text-fg"
        >
          <path d="M3 6l5 5 5-5" fill="none" stroke="currentColor" strokeWidth="1.25" />
        </svg>
      </div>
      <FieldMessages hint={hint} error={error} {...ids} />
    </div>
  );
}
