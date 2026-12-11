import type { ReactNode } from "react";

interface FieldMessagesProps {
  readonly hint: string | undefined;
  readonly hintId: string;
  readonly error: string | undefined;
  readonly errorId: string;
}

export function FieldMessages({ hint, hintId, error, errorId }: FieldMessagesProps): ReactNode {
  return (
    <>
      {hint === undefined ? null : (
        <p id={hintId} className="text-sm text-fg-muted">
          {hint}
        </p>
      )}
      {error === undefined ? null : (
        <p id={errorId} className="text-sm text-error">
          {error}
        </p>
      )}
    </>
  );
}
