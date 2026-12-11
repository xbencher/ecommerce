import type { ReactNode } from "react";

import { env } from "@/env";

export interface AuthShellProps {
  readonly eyebrow: string;
  readonly title: string;
  readonly intro?: string;
  readonly children: ReactNode;
}

export function AuthShell({ eyebrow, title, intro, children }: AuthShellProps): ReactNode {
  return (
    <main id="main" className="mx-auto flex max-w-md flex-col gap-8 px-6 py-16">
      <header className="flex flex-col gap-2">
        <p className="label-caps text-fg-muted">
          {env.BRAND_NAME} Admin · {eyebrow}
        </p>
        <h1 className="text-4xl">{title}</h1>
        {intro === undefined ? null : <p className="text-fg-muted">{intro}</p>}
      </header>
      {children}
    </main>
  );
}
