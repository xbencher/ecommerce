import type { ReactNode } from "react";

import { cx } from "../lib/cx.ts";

export type BadgeTone = "sale" | "accent" | "neutral";

const toneClasses: Record<BadgeTone, string> = {
  sale: "bg-sale text-on-sale",
  accent: "border border-link text-link",
  neutral: "border border-border-strong text-fg",
};

export interface BadgeProps {
  readonly tone?: BadgeTone;
  readonly children: ReactNode;
  readonly className?: string;
}

export function Badge({ tone = "neutral", children, className }: BadgeProps): ReactNode {
  return (
    <span
      className={cx(
        "label-caps inline-flex items-center px-2 py-1 text-[0.6875rem]",
        toneClasses[tone],
        className,
      )}
    >
      {children}
    </span>
  );
}
