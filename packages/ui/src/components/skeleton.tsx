import type { ReactNode } from "react";

import { cx } from "../lib/cx.ts";

export type SkeletonShape = "text" | "block" | "circle";

const shapeClasses: Record<SkeletonShape, string> = {
  text: "h-4 w-full",
  block: "size-full",
  circle: "aspect-square rounded-full",
};

export interface SkeletonProps {
  readonly shape?: SkeletonShape;
  /** Sizing utilities, e.g. "h-6 w-1/2" or "aspect-[4/5]". */
  readonly className?: string;
}

/**
 * Decorative loading placeholder; hidden from assistive tech. The loading region that contains
 * skeletons should carry aria-busy and a visually hidden "Loading" label.
 */
export function Skeleton({ shape = "text", className }: SkeletonProps): ReactNode {
  return (
    <div
      aria-hidden="true"
      className={cx(
        "animate-pulse bg-border-subtle motion-reduce:animate-none",
        shapeClasses[shape],
        className,
      )}
    />
  );
}
