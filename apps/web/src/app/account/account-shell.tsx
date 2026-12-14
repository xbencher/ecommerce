import { CsrfField } from "@repo/auth/forms";
import Link from "next/link";
import type { ReactNode } from "react";

/** The frame of every account sub-page: a way back, the heading, then the page. */
export function AccountShell({
  title,
  description,
  children,
  wide = false,
}: {
  readonly title: string;
  readonly description?: string;
  readonly children: ReactNode;
  readonly wide?: boolean;
}): ReactNode {
  return (
    <main
      id="main"
      className={`mx-auto flex flex-col gap-10 px-6 pt-6 pb-16 ${wide ? "max-w-6xl" : "max-w-2xl"}`}
    >
      <header className="flex flex-col gap-2">
        <Link href="/account" className="label-caps text-fg-muted">
          ← Your account
        </Link>
        <h1 className="text-4xl">{title}</h1>
        {description === undefined ? null : <p className="text-fg-muted">{description}</p>}
      </header>
      {children}
    </main>
  );
}

/** A small form that posts one Server Action with the form token (no client JavaScript). */
export function ActionButton({
  action,
  csrf,
  fields,
  label,
  variant = "link",
}: {
  readonly action: (form: FormData) => Promise<void>;
  readonly csrf: string;
  readonly fields: Readonly<Record<string, string>>;
  readonly label: string;
  readonly variant?: "link" | "danger";
}): ReactNode {
  return (
    <form action={action}>
      <CsrfField token={csrf} />
      {Object.entries(fields).map(([name, value]) => (
        <input key={name} type="hidden" name={name} value={value} />
      ))}
      <button
        type="submit"
        className={`inline-flex min-h-11 items-center text-sm underline underline-offset-4 ${variant === "danger" ? "text-error" : "text-fg"}`}
      >
        {label}
      </button>
    </form>
  );
}
