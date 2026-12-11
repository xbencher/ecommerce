import { csrfToken } from "@repo/auth";
import { Checkbox, Input } from "@repo/ui";
import type { Metadata } from "next";
import Link from "next/link";
import type { ReactNode } from "react";

import { ActionForm } from "@/components/action-form";
import { EmptyState, PageHeader, Section } from "@/components/page-header";
import { SortableList } from "@/components/sortable-list";
import { adminApi, can, must, requirePermission, type Schemas } from "@/lib/admin-api";
import { authConfig } from "@/lib/auth";

import {
  addValue,
  deleteAttribute,
  deleteValue,
  reorderValues,
  updateAttribute,
  updateValue,
} from "../actions.ts";
import { KIND_LABELS, VALUED_KINDS } from "../kinds.ts";

interface Props {
  readonly params: Promise<{ id: string }>;
}

async function load(id: string): Promise<Schemas["AttributeOut"]> {
  const api = await adminApi();
  return must(
    api.GET("/admin/catalog/attributes/{attribute_id}", {
      params: { path: { attribute_id: id } },
    }),
  );
}

export async function generateMetadata({ params }: Props): Promise<Metadata> {
  return { title: `${(await load((await params).id)).name} · Attributes` };
}

function Swatch({ hex }: { readonly hex: string | null }): ReactNode {
  if (hex === null) return null;
  return (
    <span
      aria-hidden="true"
      className="inline-block size-5 border border-border-strong align-middle"
      style={{ backgroundColor: hex }}
    />
  );
}

export default async function AttributePage({ params }: Props): Promise<ReactNode> {
  const { id } = await params;
  const profile = await requirePermission("attributes:read");
  const manage = can(profile, "attributes:manage");
  const [attribute, csrf] = await Promise.all([load(id), csrfToken(authConfig)]);
  const valued = VALUED_KINDS.has(attribute.kind);
  const colour = attribute.kind === "color";

  return (
    <main id="main" className="mx-auto flex w-full max-w-5xl flex-col gap-12 px-6 py-12">
      <PageHeader
        title={attribute.name}
        description={`${KIND_LABELS[attribute.kind] ?? attribute.kind} · code ${attribute.code}${attribute.is_variant_axis ? " · variant option" : ""}`}
        back={<Link href="/catalog/attributes">← All attributes</Link>}
      />

      {manage ? (
        <Section id="details" title="Details">
          <ActionForm
            action={updateAttribute.bind(null, attribute.id)}
            csrf={csrf}
            submitLabel="Save details"
          >
            <input type="hidden" name="expected_updated_at" value={attribute.updated_at} />
            <div className="grid gap-5 md:grid-cols-2">
              <Input
                label="Name"
                name="name"
                required
                maxLength={80}
                defaultValue={attribute.name}
              />
              <Input label="Unit" name="unit" maxLength={16} defaultValue={attribute.unit ?? ""} />
              <Checkbox
                label="Filterable on the storefront"
                name="is_filterable"
                defaultChecked={attribute.is_filterable}
              />
            </div>
          </ActionForm>
        </Section>
      ) : null}

      {valued ? (
        <Section id="values" title="Values" description="The choices offered, in display order.">
          {attribute.values.length === 0 ? (
            <EmptyState title="No values yet">
              <p className="text-fg-muted">
                Products cannot use this attribute until it has values.
              </p>
            </EmptyState>
          ) : manage ? (
            <>
              <ul className="flex flex-col divide-y divide-border border-y border-border">
                {attribute.values.map((value) => (
                  <li key={value.id} className="flex flex-wrap items-end gap-4 py-4">
                    <ActionForm
                      action={updateValue.bind(null, attribute.id, value.id)}
                      csrf={csrf}
                      submitLabel="Save"
                      variant="secondary"
                      className="flex-1 md:flex-row md:items-end"
                    >
                      <span className="min-h-11 content-center font-mono text-sm">
                        {value.code}
                      </span>
                      <Input
                        label="Label"
                        name="label"
                        required
                        maxLength={80}
                        defaultValue={value.label}
                      />
                      {colour ? (
                        <Input
                          label="Colour"
                          name="hex_color"
                          required
                          pattern="#[0-9A-Fa-f]{6}"
                          defaultValue={value.hex_color ?? ""}
                        />
                      ) : null}
                      <Swatch hex={value.hex_color} />
                    </ActionForm>
                    <ActionForm
                      action={deleteValue.bind(null, attribute.id, value.id)}
                      csrf={csrf}
                      submitLabel="Delete"
                      variant="ghost"
                      confirm={`Delete ${value.label}?`}
                    />
                  </li>
                ))}
              </ul>
              {attribute.values.length > 1 ? (
                <SortableList
                  label={`${attribute.name} values`}
                  csrf={csrf}
                  action={reorderValues.bind(null, attribute.id)}
                  items={attribute.values.map((value) => ({
                    id: value.id,
                    label: value.label,
                    content: (
                      <span className="flex items-center gap-3">
                        <Swatch hex={value.hex_color} />
                        {value.label}
                      </span>
                    ),
                  }))}
                />
              ) : null}
            </>
          ) : (
            <ul className="flex flex-wrap gap-3">
              {attribute.values.map((value) => (
                <li key={value.id} className="flex items-center gap-2">
                  <Swatch hex={value.hex_color} />
                  {value.label}
                </li>
              ))}
            </ul>
          )}

          {manage ? (
            <ActionForm
              action={addValue.bind(null, attribute.id)}
              csrf={csrf}
              submitLabel="Add value"
              resetOnSuccess
              className="md:flex-row md:items-end"
            >
              <Input
                label="Code"
                name="code"
                required
                maxLength={64}
                pattern="[a-z0-9]+(-[a-z0-9]+)*"
                hint="e.g. noir"
              />
              <Input label="Label" name="label" required maxLength={80} hint="e.g. Noir" />
              {colour ? (
                <Input
                  label="Colour"
                  name="hex_color"
                  required
                  pattern="#[0-9A-Fa-f]{6}"
                  hint="e.g. #1A1A1A"
                />
              ) : null}
            </ActionForm>
          ) : null}
        </Section>
      ) : null}

      {manage ? (
        <Section
          id="delete"
          title="Delete attribute"
          description="Only possible while no product or variant uses it."
        >
          <ActionForm
            action={deleteAttribute.bind(null, attribute.id)}
            csrf={csrf}
            submitLabel="Delete attribute"
            variant="secondary"
            confirm={`Delete ${attribute.name}? This cannot be undone.`}
          />
        </Section>
      ) : null}
    </main>
  );
}
