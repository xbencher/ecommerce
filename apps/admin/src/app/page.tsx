import type { ReactNode } from "react";

import { env } from "@/env";

export default function AdminHomePage(): ReactNode {
  return (
    <main id="main" className="mx-auto flex max-w-5xl flex-col gap-4 px-6 py-16">
      <p className="label-caps text-fg-muted">Administration</p>
      <h1 className="text-4xl">{env.BRAND_NAME} Admin</h1>
      <p className="text-fg-muted">Sign-in and the admin modules arrive in later checkpoints.</p>
    </main>
  );
}
