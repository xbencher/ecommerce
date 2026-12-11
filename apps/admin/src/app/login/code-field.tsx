import { Input } from "@repo/ui";
import type { ReactNode } from "react";

export function CodeField(): ReactNode {
  return (
    <Input
      label="6-digit code"
      name="code"
      inputMode="numeric"
      autoComplete="one-time-code"
      pattern="\d{6}"
      maxLength={6}
      required
    />
  );
}
