import { csrfToken } from "@repo/auth";
import { Badge, Checkbox, Input, Textarea } from "@repo/ui";
import type { Route } from "next";
import Link from "next/link";
import type { ReactNode } from "react";

import { ActionForm, type FormAction } from "@/components/action-form";
import { EmptyState, PageHeader, Section } from "@/components/page-header";
import { SeoFields } from "@/components/seo-fields";
import type { Schemas } from "@/lib/admin-api";
import { authConfig } from "@/lib/auth";
import { when } from "@/lib/operations";

/** What differs between CMS pages and journal posts; everything else is shared. */
export interface DocumentKind {
  readonly journal: boolean;
  readonly list: Route;
  readonly item: (id: string) => Route<`/content/pages/${string}` | `/content/journal/${string}`>;
  readonly plural: string;
  readonly singular: string;
}

export const PAGES: DocumentKind = {
  journal: false,
  list: "/content/pages",
  item: (id) => `/content/pages/${id}`,
  plural: "Pages",
  singular: "page",
};
export const POSTS: DocumentKind = {
  journal: true,
  list: "/content/journal",
  item: (id) => `/content/journal/${id}`,
  plural: "Journal",
  singular: "post",
};

const MARKDOWN_HINT =
  "Markdown: ## for headings, **bold**, *italic*, - for lists, [text](/link). HTML is shown as text, never run.";

function DocumentFields({
  kind,
  doc,
}: {
  readonly kind: DocumentKind;
  readonly doc?: Schemas["PageOut"];
}): ReactNode {
  return (
    <>
      <div className="grid gap-4 md:grid-cols-2">
        <Input
          label="Title"
          name="title"
          maxLength={200}
          defaultValue={doc?.title ?? ""}
          required
        />
        {kind.journal ? (
          <Input
            label="URL slug"
            name="slug"
            maxLength={120}
            hint="Shown at /journal/<slug>."
            defaultValue={doc === undefined ? "" : doc.path.slice(1)}
            required
          />
        ) : (
          <Input
            label="Address"
            name="path"
            maxLength={200}
            hint="Shown at /pages<address>, e.g. /about or /legal/privacy."
            defaultValue={doc?.path ?? ""}
            required
          />
        )}
      </div>
      <Textarea
        label="Excerpt"
        name="excerpt"
        rows={2}
        maxLength={500}
        hint="A sentence or two for listings and search results."
        defaultValue={doc?.excerpt ?? ""}
      />
      <Textarea
        label="Body"
        name="body"
        rows={16}
        maxLength={20_000}
        hint={MARKDOWN_HINT}
        defaultValue={doc?.body ?? ""}
      />
      <Checkbox label="Published" name="published" defaultChecked={doc?.status === "published"} />
    </>
  );
}

export async function DocumentList({
  kind,
  docs,
  create,
}: {
  readonly kind: DocumentKind;
  readonly docs: readonly Schemas["PageSummary"][];
  readonly create: FormAction;
}): Promise<ReactNode> {
  return (
    <main id="main" className="mx-auto flex w-full max-w-6xl flex-col gap-10 px-6 py-12">
      <PageHeader back={<Link href="/content">← Content</Link>} title={kind.plural} />
      <Section id="all" title={`All ${kind.singular}s`}>
        {docs.length === 0 ? (
          <EmptyState title={`No ${kind.singular}s yet`} />
        ) : (
          <ul className="flex flex-col divide-y divide-border border-y border-border">
            {docs.map((doc) => (
              <li key={doc.id} className="flex flex-wrap items-center justify-between gap-4 py-3">
                <span className="flex flex-col">
                  <Link href={kind.item(doc.id)}>{doc.title}</Link>
                  <span className="text-sm text-fg-muted">
                    {doc.url}
                    {doc.published_at === null ? "" : ` · published ${when(doc.published_at)}`}
                  </span>
                </span>
                <Badge tone={doc.status === "published" ? "accent" : "neutral"}>
                  {doc.status === "published" ? "Published" : "Draft"}
                </Badge>
              </li>
            ))}
          </ul>
        )}
      </Section>
      <Section id="new" title={`New ${kind.singular}`}>
        <ActionForm
          action={create}
          csrf={await csrfToken(authConfig)}
          submitLabel={`Create ${kind.singular}`}
        >
          <DocumentFields kind={kind} />
        </ActionForm>
      </Section>
    </main>
  );
}

export interface DocumentEditorProps {
  readonly kind: DocumentKind;
  readonly doc: Schemas["PageOut"];
  readonly seo: Schemas["SeoOut"];
  readonly save: FormAction;
  readonly remove: FormAction;
  /** Null when the admin may not edit SEO. */
  readonly saveSeo: FormAction | null;
}

export async function DocumentEditor({
  kind,
  doc,
  seo,
  save,
  remove,
  saveSeo,
}: DocumentEditorProps): Promise<ReactNode> {
  const csrf = await csrfToken(authConfig);
  return (
    <main id="main" className="mx-auto flex w-full max-w-6xl flex-col gap-10 px-6 py-12">
      <PageHeader
        back={<Link href={kind.list}>← {kind.plural}</Link>}
        title={doc.title}
        description={
          doc.status === "published"
            ? `Live at ${doc.url}. Changing its address leaves a redirect from the old one.`
            : "Draft: not visible on the storefront."
        }
      />
      <Section id="content" title="Content">
        <ActionForm action={save} csrf={csrf} submitLabel="Save">
          <input type="hidden" name="version" value={doc.updated_at} />
          <DocumentFields kind={kind} doc={doc} />
        </ActionForm>
      </Section>
      <Section id="seo" title="Search and sharing">
        <SeoFields seo={seo} csrf={csrf} action={saveSeo} images={[]} />
      </Section>
      <Section id="delete" title="Delete">
        <ActionForm
          action={remove}
          csrf={csrf}
          submitLabel={`Delete ${kind.singular}`}
          variant="secondary"
          confirm={`Delete “${doc.title}”?`}
        />
      </Section>
    </main>
  );
}
