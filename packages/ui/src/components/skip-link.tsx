import type { ReactNode } from "react";

/** First focusable element on every page: jumps keyboard users past navigation (WCAG 2.4.1). */
export function SkipLink({ href = "#main" }: { readonly href?: `#${string}` }): ReactNode {
  return (
    <a
      href={href}
      className="label-caps sr-only bg-primary px-4 py-3 text-on-primary focus:not-sr-only focus:fixed focus:top-4 focus:left-4 focus:z-50"
    >
      Skip to content
    </a>
  );
}
