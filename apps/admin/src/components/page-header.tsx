import type { ReactNode } from "react";

export interface PageHeaderProps {
  readonly title: string;
  readonly description?: string;
  /** Breadcrumb-style link back, rendered above the title. */
  readonly back?: ReactNode;
  readonly actions?: ReactNode;
}

export function PageHeader({ title, description, back, actions }: PageHeaderProps): ReactNode {
  return (
    <header className="flex flex-wrap items-end justify-between gap-6">
      <div className="flex flex-col gap-2">
        {back}
        <h1 className="text-4xl">{title}</h1>
        {description === undefined ? null : <p className="text-fg-muted">{description}</p>}
      </div>
      {actions}
    </header>
  );
}

export function Section({
  id,
  title,
  description,
  children,
}: {
  readonly id: string;
  readonly title: string;
  readonly description?: string;
  readonly children: ReactNode;
}): ReactNode {
  return (
    <section aria-labelledby={`${id}-heading`} id={id} className="flex scroll-mt-8 flex-col gap-5">
      <div className="flex flex-col gap-1">
        <h2 id={`${id}-heading`} className="text-2xl">
          {title}
        </h2>
        {description === undefined ? null : <p className="text-fg-muted">{description}</p>}
      </div>
      {children}
    </section>
  );
}

export function EmptyState({
  title,
  children,
}: {
  readonly title: string;
  readonly children?: ReactNode;
}): ReactNode {
  return (
    <div className="flex flex-col items-start gap-3 border border-dashed border-border-strong px-6 py-10">
      <p className="text-xl">{title}</p>
      {children}
    </div>
  );
}
