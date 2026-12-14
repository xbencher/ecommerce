import type { ButtonHTMLAttributes, ReactNode } from "react";

import { cx } from "../lib/cx.ts";

export type ButtonVariant = "primary" | "secondary" | "ghost";
export type ButtonSize = "md" | "lg";

export interface ButtonStyleOptions {
  readonly variant?: ButtonVariant;
  readonly size?: ButtonSize;
  readonly fullWidth?: boolean;
}

// A quick lift on hover and a press on click: enabled filled buttons only, skipped under
// reduced motion.
const lift =
  "motion-safe:not-disabled:not-aria-disabled:hover:scale-105 motion-safe:not-disabled:not-aria-disabled:active:scale-[0.98]";

const variantClasses: Record<ButtonVariant, string> = {
  primary: `${lift} border border-primary bg-primary text-on-primary hover:border-primary-hover hover:bg-primary-hover hover:text-on-primary-hover`,
  secondary: `${lift} border border-fg bg-transparent text-fg hover:bg-fg hover:text-surface`,
  ghost: "border border-transparent bg-transparent text-fg underline-offset-4 hover:underline",
};

// Both sizes keep a ≥ 44px touch target.
const sizeClasses: Record<ButtonSize, string> = {
  md: "min-h-11 px-6 text-sm",
  lg: "min-h-13 px-8 text-base",
};

/** Button styling for elements that are not <button>, e.g. a Next.js <Link>. */
export function buttonClassName({
  variant = "primary",
  size = "md",
  fullWidth = false,
}: ButtonStyleOptions = {}): string {
  return cx(
    // Pill shape, sentence case.
    "inline-flex cursor-pointer items-center justify-center gap-2 rounded-full font-medium no-underline",
    "transition-[color,background-color,border-color,transform] duration-fast ease-standard",
    "disabled:cursor-not-allowed disabled:opacity-50 aria-disabled:cursor-not-allowed aria-disabled:opacity-50",
    variantClasses[variant],
    sizeClasses[size],
    fullWidth && "w-full",
  );
}

export interface ButtonProps
  extends ButtonStyleOptions, Omit<ButtonHTMLAttributes<HTMLButtonElement>, "className"> {
  /** Shows a spinner, sets aria-busy and blocks repeat submits. */
  readonly loading?: boolean;
  readonly className?: string;
}

export function Button({
  variant,
  size,
  fullWidth,
  loading = false,
  className,
  type = "button",
  disabled,
  children,
  ...rest
}: ButtonProps): ReactNode {
  return (
    <button
      {...rest}
      type={type}
      disabled={disabled === true || loading}
      aria-busy={loading || undefined}
      className={cx(
        buttonClassName({
          ...(variant === undefined ? {} : { variant }),
          ...(size === undefined ? {} : { size }),
          ...(fullWidth === undefined ? {} : { fullWidth }),
        }),
        className,
      )}
    >
      {loading ? (
        <span
          aria-hidden="true"
          className="size-4 animate-spin rounded-full border-2 border-current border-t-transparent"
        />
      ) : null}
      {children}
    </button>
  );
}
