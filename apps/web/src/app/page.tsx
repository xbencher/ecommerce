import type { ReactNode } from "react";

import { env } from "@/env";

export default function HomePage(): ReactNode {
  return (
    <main
      id="main"
      className="mx-auto flex min-h-dvh max-w-5xl flex-col justify-center gap-6 px-6 py-24"
    >
      <p className="label-caps text-fg-muted">Ready to wear · Made to order</p>
      <h1 className="text-5xl sm:text-7xl">{env.BRAND_NAME}</h1>
      <p className="max-w-xl text-lg text-fg-muted">
        Bandanas, mufflers and handbags — ready to wear or made to order.
      </p>
    </main>
  );
}
