import type { ReactNode } from "react";

import { env } from "@/env";

export default function HomePage(): ReactNode {
  return (
    <main id="main">
      <h1>{env.BRAND_NAME}</h1>
      <p>Bandanas, mufflers and handbags — ready to wear or made to order.</p>
    </main>
  );
}
