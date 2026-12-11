import type { ReactNode } from "react";

import { env } from "@/env";

export default function AdminHomePage(): ReactNode {
  return (
    <main id="main">
      <h1>{env.BRAND_NAME} Admin</h1>
      <p>Sign-in and the admin modules arrive in later checkpoints.</p>
    </main>
  );
}
