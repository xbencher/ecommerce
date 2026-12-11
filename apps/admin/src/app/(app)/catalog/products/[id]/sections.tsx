import { Checkbox, Input, Select, Textarea } from "@repo/ui";
import Link from "next/link";
import type { ReactNode } from "react";

import { ActionForm } from "@/components/action-form";
import { EmptyState, Section } from "@/components/page-header";
import { SortableList } from "@/components/sortable-list";
import { Thumbnail } from "@/components/thumbnail";
import type { Schemas } from "@/lib/admin-api";
import { toRupees } from "@/lib/money-input";

import {
  createVariant,
  deleteMedia,
  deleteVariant,
  reorderMedia,
  reorderVariants,
  setAttributes,
  setRelated,
  setStatus,
  updateMedia,
  updateProduct,
  updateVariant,
  uploadMedia,
} from "../actions.ts";
import { displayPrice, GST_SLABS, STATUS_LABELS, toIstInput } from "../routes.ts";

type Product = Schemas["ProductDetail"];
type Variant = Schemas["VariantOut"];
type Link_ = Schemas["CategoryAttributeOut"];
type Attribute = Schemas["AttributeOut"];

const MONEY_PATTERN = "[0-9,]+(\\.[0-9]{1,2})?";

/** What the signed-in admin may change on this page. */
export interface Rights {
  readonly update: boolean;
  readonly pricing: boolean;
  readonly publish: boolean;
  readonly upload: boolean;
  readonly removeMedia: boolean;
}

interface Common {
  readonly product: Product;
  readonly csrf: string;
  readonly rights: Rights;
}

function MoneyField({
  label,
  name,
  value,
  editable,
  currency,
  required = false,
  hint,
}: {
  readonly label: string;
  readonly name: string;
  readonly value: number | null;
  readonly editable: boolean;
  readonly currency: string;
  readonly required?: boolean;
  readonly hint?: string;
}): ReactNode {
  if (!editable) {
    // Not rendered as an input, so the value is never sent and the API's pricing check is not hit.
    return (
      <p className="flex flex-col gap-1">
        <span className="label-caps text-fg-muted">{label}</span>
        <span className="tabular-nums">{value === null ? "—" : displayPrice(value, currency)}</span>
      </p>
    );
  }
  return (
    <Input
      label={label}
      name={name}
      required={required}
      inputMode="decimal"
      pattern={MONEY_PATTERN}
      defaultValue={value === null ? "" : toRupees(value)}
      {...(hint === undefined ? {} : { hint })}
    />
  );
}

// ---------------------------------------------------------------- status

export function StatusSection({
  product,
  csrf,
  rights,
  problems,
}: Common & { readonly problems: readonly Schemas["PublishProblem"][] }): ReactNode {
  return (
    <Section
      id="status"
      title="Status"
      description="Drafts and archived products are hidden. Scheduled products appear at the chosen time."
    >
      {problems.length === 0 ? (
        <p className="text-fg-muted">Ready to publish.</p>
      ) : (
        <div role="status" className="border border-border p-5">
          <p className="mb-2">Before it can be published:</p>
          <ul className="list-disc pl-5 text-fg-muted">
            {problems.map((problem) => (
              <li key={problem.code}>{problem.detail}</li>
            ))}
          </ul>
        </div>
      )}
      {rights.publish ? (
        <ActionForm
          action={setStatus.bind(null, product.id)}
          csrf={csrf}
          submitLabel="Save status"
          className="md:flex-row md:items-end"
        >
          <input type="hidden" name="expected_updated_at" value={product.updated_at} />
          <Select
            label="Status"
            name="status"
            options={Object.entries(STATUS_LABELS).map(([value, label]) => ({ value, label }))}
            defaultValue={product.status}
          />
          <label className="flex flex-col gap-2">
            <span className="label-caps">Publish at (IST)</span>
            <input
              type="datetime-local"
              name="publish_at"
              defaultValue={product.publish_at === null ? "" : toIstInput(product.publish_at)}
              className="min-h-11 border border-border-strong bg-bg px-3"
              aria-describedby="publish-at-hint"
            />
            <span id="publish-at-hint" className="text-sm text-fg-muted">
              Only for “Scheduled”.
            </span>
          </label>
        </ActionForm>
      ) : null}
    </Section>
  );
}

// ---------------------------------------------------------------- details

export function DetailsSection({
  product,
  csrf,
  rights,
  categories,
}: Common & { readonly categories: readonly { value: string; label: string }[] }): ReactNode {
  if (!rights.update) {
    return (
      <Section id="details" title="Details">
        <dl className="grid gap-x-8 gap-y-3 sm:grid-cols-[max-content_1fr]">
          <dt className="text-fg-muted">Price</dt>
          <dd>{displayPrice(product.base_price_minor, product.currency)}</dd>
          <dt className="text-fg-muted">Subtitle</dt>
          <dd>{product.subtitle ?? "—"}</dd>
          <dt className="text-fg-muted">Lead time</dt>
          <dd>{product.lead_time_days} days</dd>
        </dl>
      </Section>
    );
  }
  return (
    <Section
      id="details"
      title="Details"
      description="Descriptions use Markdown: **bold**, *italic*, lists and links. HTML is not allowed."
    >
      <ActionForm
        action={updateProduct.bind(null, product.id)}
        csrf={csrf}
        submitLabel="Save details"
      >
        <input type="hidden" name="expected_updated_at" value={product.updated_at} />
        <div className="grid gap-5 md:grid-cols-2">
          <Input label="Name" name="name" required maxLength={200} defaultValue={product.name} />
          <Input
            label="URL slug"
            name="slug"
            required
            maxLength={160}
            pattern="[a-z0-9]+(-[a-z0-9]+)*"
            hint="Changing it keeps the old address working with a permanent redirect."
            defaultValue={product.slug}
          />
          <Select
            label="Category"
            name="category_id"
            options={categories}
            defaultValue={product.category_id}
          />
          <Input
            label="Subtitle"
            name="subtitle"
            maxLength={200}
            defaultValue={product.subtitle ?? ""}
          />
          <MoneyField
            label="Price (₹)"
            name="base_price"
            required
            value={product.base_price_minor}
            editable={rights.pricing}
            currency={product.currency}
            hint="Including GST."
          />
          <MoneyField
            label="Compare-at price (₹)"
            name="compare_at_price"
            value={product.compare_at_price_minor}
            editable={rights.pricing}
            currency={product.currency}
            hint="Optional; shown struck through. Must be higher than the price."
          />
          <Input
            label="Lead time (days)"
            name="lead_time_days"
            type="number"
            min={0}
            max={365}
            required
            defaultValue={String(product.lead_time_days)}
          />
          <Input
            label="HSN code"
            name="hsn_code"
            maxLength={8}
            pattern="[0-9]{4,8}"
            defaultValue={product.hsn_code ?? ""}
          />
          <Select
            label="GST rate"
            name="gst_percent"
            options={GST_SLABS.map((slab) => ({ value: String(slab), label: `${String(slab)}%` }))}
            defaultValue={String(product.gst_rate_bps / 100)}
          />
          <div className="flex flex-col">
            <Checkbox
              label="Sold ready-made"
              name="is_ready_stock"
              defaultChecked={product.is_ready_stock}
            />
            <Checkbox
              label="Can be customised"
              name="is_customizable"
              defaultChecked={product.is_customizable}
            />
          </div>
        </div>
        <Textarea
          label="Description"
          name="description"
          rows={8}
          maxLength={20_000}
          defaultValue={product.description}
        />
        <Textarea
          label="Care instructions"
          name="care_instructions"
          rows={5}
          maxLength={20_000}
          defaultValue={product.care_instructions}
        />
        <Textarea
          label="Size guide"
          name="size_guide"
          rows={5}
          maxLength={20_000}
          hint="Markdown tables work: | Size | Chest (cm) |"
          defaultValue={product.size_guide}
        />
      </ActionForm>
    </Section>
  );
}

// ---------------------------------------------------------------- media

function variantName(variant: Variant): string {
  const options = variant.options.map((option) => option.label).join(" / ");
  return options === "" ? variant.sku : `${options} (${variant.sku})`;
}

export function MediaSection({ product, csrf, rights }: Common): ReactNode {
  const variants = product.variants.map((variant) => ({
    value: variant.id,
    label: variantName(variant),
  }));
  return (
    <Section
      id="media"
      title="Images"
      description="The first image is the cover. JPEG, PNG or WebP up to 15 MB; files are re-encoded and stripped of metadata."
    >
      {product.media.length === 0 ? (
        <EmptyState title="No images yet">
          <p className="text-fg-muted">A product needs at least one image to be published.</p>
        </EmptyState>
      ) : (
        <ul className="grid gap-6 sm:grid-cols-2">
          {product.media.map((media, index) => (
            <li key={media.id} className="flex gap-4 border border-border p-4">
              <Thumbnail src={media.url} alt={media.alt_text} size={96} />
              <div className="flex min-w-0 flex-1 flex-col gap-3">
                <span className="text-sm text-fg-muted">
                  {index === 0 ? "Cover · " : ""}
                  {media.width}×{media.height}
                </span>
                {rights.update ? (
                  <ActionForm
                    action={updateMedia.bind(null, product.id, media.id)}
                    csrf={csrf}
                    submitLabel="Save"
                    variant="secondary"
                  >
                    <Input
                      label="Alt text"
                      name="alt_text"
                      required
                      maxLength={300}
                      defaultValue={media.alt_text}
                    />
                    {variants.length === 0 ? null : (
                      <Select
                        label="Shown for variant"
                        name="variant_id"
                        placeholder="All variants"
                        options={variants}
                        defaultValue={media.variant_id ?? ""}
                      />
                    )}
                  </ActionForm>
                ) : (
                  <p>{media.alt_text}</p>
                )}
                {rights.removeMedia ? (
                  <ActionForm
                    action={deleteMedia.bind(null, product.id, media.id)}
                    csrf={csrf}
                    submitLabel="Remove image"
                    variant="ghost"
                    confirm="Remove this image?"
                  />
                ) : null}
              </div>
            </li>
          ))}
        </ul>
      )}
      {rights.update && product.media.length > 1 ? (
        <SortableList
          label="Images"
          csrf={csrf}
          action={reorderMedia.bind(null, product.id)}
          items={product.media.map((media, index) => ({
            id: media.id,
            label: media.alt_text,
            content: (
              <span className="flex items-center gap-3">
                <Thumbnail src={media.url} alt="" size={40} />
                <span className="truncate">
                  {index + 1}. {media.alt_text}
                </span>
              </span>
            ),
          }))}
        />
      ) : null}
      {rights.upload ? (
        <ActionForm
          action={uploadMedia.bind(null, product.id)}
          csrf={csrf}
          submitLabel="Upload image"
          resetOnSuccess
        >
          <label className="flex flex-col gap-2">
            <span className="label-caps">Image</span>
            <input
              type="file"
              name="image"
              required
              accept="image/jpeg,image/png,image/webp"
              className="min-h-11 border border-border-strong bg-bg p-2"
            />
          </label>
          <Input
            label="Alt text"
            name="alt_text"
            required
            maxLength={300}
            hint="What the image shows, for people using screen readers, e.g. “Carré scarf, folded, in noir”."
          />
          {variants.length === 0 ? null : (
            <Select
              label="Shown for variant"
              name="variant_id"
              placeholder="All variants"
              options={variants}
            />
          )}
        </ActionForm>
      ) : null}
    </Section>
  );
}

// ---------------------------------------------------------------- variants

export interface Axis {
  readonly attribute: Link_;
  readonly values: Attribute["values"];
}

function VariantFields({
  variant,
  rights,
  currency,
}: {
  readonly variant: Variant | null;
  readonly rights: Rights;
  readonly currency: string;
}): ReactNode {
  return (
    <div className="grid gap-5 sm:grid-cols-2 lg:grid-cols-4">
      <Input
        label="SKU"
        name="sku"
        required
        maxLength={64}
        pattern="[A-Za-z0-9][A-Za-z0-9\-]{1,63}"
        defaultValue={variant?.sku ?? ""}
      />
      <MoneyField
        label="Price (₹)"
        name="price"
        value={variant?.price_minor ?? null}
        editable={rights.pricing}
        currency={currency}
        hint="Empty: the product price."
      />
      <MoneyField
        label="Compare-at (₹)"
        name="compare_at_price"
        value={variant?.compare_at_price_minor ?? null}
        editable={rights.pricing}
        currency={currency}
      />
      <Input
        label="Weight (g)"
        name="weight_grams"
        type="number"
        min={1}
        max={100_000}
        defaultValue={
          variant?.weight_grams === null || variant === null ? "" : String(variant.weight_grams)
        }
      />
      <Checkbox label="Available" name="is_active" defaultChecked={variant?.is_active ?? true} />
    </div>
  );
}

export function VariantsSection({
  product,
  csrf,
  rights,
  axes,
}: Common & { readonly axes: readonly Axis[] }): ReactNode {
  const ready = axes.every((axis) => axis.values.length > 0);
  return (
    <Section
      id="variants"
      title="Variants"
      description={
        axes.length === 0
          ? "This category has no variant options, so the product has a single variant."
          : `One variant per combination of ${axes.map((axis) => axis.attribute.name.toLowerCase()).join(" and ")}. SKUs are never reused.`
      }
    >
      {product.variants.length === 0 ? (
        <EmptyState title="No variants yet">
          <p className="text-fg-muted">
            A product needs at least one available variant to be sold.
          </p>
        </EmptyState>
      ) : (
        <ul className="flex flex-col divide-y divide-border border-y border-border">
          {product.variants.map((variant) => (
            <li key={variant.id} className="flex flex-col gap-4 py-5">
              <h3 className="text-lg">{variantName(variant)}</h3>
              {rights.update ? (
                <>
                  <ActionForm
                    action={updateVariant.bind(null, product.id, variant.id)}
                    csrf={csrf}
                    submitLabel="Save variant"
                    variant="secondary"
                  >
                    <input type="hidden" name="expected_updated_at" value={variant.updated_at} />
                    <VariantFields variant={variant} rights={rights} currency={product.currency} />
                  </ActionForm>
                  <ActionForm
                    action={deleteVariant.bind(null, product.id, variant.id)}
                    csrf={csrf}
                    submitLabel="Remove variant"
                    variant="ghost"
                    confirm={`Remove ${variant.sku}? It stays in past orders; the SKU cannot be reused.`}
                  />
                </>
              ) : (
                <p className="text-fg-muted">
                  {variant.price_minor === null
                    ? "Product price"
                    : displayPrice(variant.price_minor, product.currency)}
                  {variant.is_active ? "" : " · unavailable"}
                </p>
              )}
            </li>
          ))}
        </ul>
      )}
      {rights.update && product.variants.length > 1 ? (
        <SortableList
          label="Variants"
          csrf={csrf}
          action={reorderVariants.bind(null, product.id)}
          items={product.variants.map((variant) => ({
            id: variant.id,
            label: variantName(variant),
            content: variantName(variant),
          }))}
        />
      ) : null}
      {rights.update ? (
        ready ? (
          <div className="flex flex-col gap-4">
            <h3 className="text-lg">Add a variant</h3>
            <ActionForm
              action={createVariant.bind(null, product.id)}
              csrf={csrf}
              submitLabel="Add variant"
              resetOnSuccess
            >
              {axes.length === 0 ? null : (
                <div className="grid gap-5 sm:grid-cols-2 lg:grid-cols-4">
                  {axes.map((axis) => (
                    <div key={axis.attribute.attribute_id}>
                      <input type="hidden" name="axis" value={axis.attribute.attribute_id} />
                      <Select
                        label={axis.attribute.name}
                        name={`option:${axis.attribute.attribute_id}`}
                        required
                        placeholder="Choose"
                        options={axis.values.map((value) => ({
                          value: value.id,
                          label: value.label,
                        }))}
                      />
                    </div>
                  ))}
                </div>
              )}
              <VariantFields variant={null} rights={rights} currency={product.currency} />
            </ActionForm>
          </div>
        ) : (
          <p className="text-fg-muted">
            Add values to every variant option of the category before adding variants.
          </p>
        )
      ) : null}
    </Section>
  );
}

// ---------------------------------------------------------------- attributes

function AttributeInput({
  link,
  values,
  current,
}: {
  readonly link: Link_;
  readonly values: Attribute["values"];
  readonly current: Schemas["ProductAttributeOut"] | undefined;
}): ReactNode {
  const name = `value:${link.attribute_id}`;
  const label = `${link.name}${link.is_required ? " (required)" : ""}`;
  switch (link.kind) {
    case "multiselect":
      return (
        <fieldset className="flex flex-col gap-1">
          <legend className="label-caps mb-2">{label}</legend>
          {values.map((value) => (
            <Checkbox
              key={value.id}
              label={value.label}
              name={name}
              value={value.id}
              defaultChecked={current?.value_ids.includes(value.id) ?? false}
            />
          ))}
        </fieldset>
      );
    case "select":
    case "color":
      return (
        <Select
          label={label}
          name={name}
          placeholder="Not set"
          options={values.map((value) => ({ value: value.id, label: value.label }))}
          defaultValue={current?.value_ids[0] ?? ""}
        />
      );
    case "boolean":
      return (
        <Select
          label={label}
          name={name}
          placeholder="Not set"
          options={[
            { value: "yes", label: "Yes" },
            { value: "no", label: "No" },
          ]}
          defaultValue={
            current?.boolean === null || current === undefined ? "" : current.boolean ? "yes" : "no"
          }
        />
      );
    case "number":
      return (
        <Input
          label={label}
          name={name}
          type="number"
          step="any"
          defaultValue={
            current?.number === null || current === undefined ? "" : String(current.number)
          }
        />
      );
    case "text":
      return <Input label={label} name={name} maxLength={500} defaultValue={current?.text ?? ""} />;
  }
}

function attributeText(attribute: Schemas["ProductAttributeOut"]): string {
  if (attribute.labels.length > 0) return attribute.labels.join(", ");
  if (attribute.text !== null) return attribute.text;
  if (attribute.number !== null) return String(attribute.number);
  if (attribute.boolean !== null) return attribute.boolean ? "Yes" : "No";
  return "—";
}

export function AttributesSection({
  product,
  csrf,
  rights,
  links,
  valuesOf,
}: Common & {
  readonly links: readonly Link_[];
  readonly valuesOf: ReadonlyMap<string, Attribute["values"]>;
}): ReactNode {
  const current = new Map(
    product.attributes.map((attribute) => [attribute.attribute_id, attribute]),
  );
  return (
    <Section
      id="attributes"
      title="Attributes"
      description="Properties shown on the product page and used by filters."
    >
      {links.length === 0 ? (
        <EmptyState title="No attributes for this category">
          <p className="text-fg-muted">
            <Link href={`/catalog/categories/${product.category_id}`}>
              Link attributes to the category
            </Link>{" "}
            to describe its products.
          </p>
        </EmptyState>
      ) : rights.update ? (
        <ActionForm
          action={setAttributes.bind(null, product.id)}
          csrf={csrf}
          submitLabel="Save attributes"
        >
          <div className="grid gap-5 md:grid-cols-2">
            {links.map((link) => (
              <div key={link.attribute_id}>
                <input type="hidden" name="attribute" value={link.attribute_id} />
                <input type="hidden" name={`kind:${link.attribute_id}`} value={link.kind} />
                <AttributeInput
                  link={link}
                  values={valuesOf.get(link.attribute_id) ?? []}
                  current={current.get(link.attribute_id)}
                />
              </div>
            ))}
          </div>
        </ActionForm>
      ) : (
        <dl className="grid gap-x-8 gap-y-3 sm:grid-cols-[max-content_1fr]">
          {product.attributes.map((attribute) => (
            <div key={attribute.attribute_id} className="contents">
              <dt className="text-fg-muted">{attribute.name}</dt>
              <dd>{attributeText(attribute)}</dd>
            </div>
          ))}
        </dl>
      )}
    </Section>
  );
}

// ---------------------------------------------------------------- related

export function RelatedSection({
  product,
  csrf,
  rights,
  search,
  candidates,
}: Common & {
  readonly search: string;
  readonly candidates: readonly Schemas["ProductSummary"][];
}): ReactNode {
  const chosen = new Set(product.related.map((related) => related.id));
  const extra = candidates.filter(
    (candidate) => candidate.id !== product.id && !chosen.has(candidate.id),
  );
  return (
    <Section
      id="related"
      title="Related products"
      description="Up to 12, shown as “You may also like”, in this order."
    >
      {rights.update ? (
        <>
          <search>
            <form method="get" className="flex flex-wrap items-end gap-4">
              <Input
                label="Find products to add"
                name="related"
                type="search"
                maxLength={100}
                defaultValue={search}
              />
              <button type="submit" className="min-h-11 border border-border-strong px-5">
                Search
              </button>
            </form>
          </search>
          <ActionForm
            action={setRelated.bind(null, product.id)}
            csrf={csrf}
            submitLabel="Save related products"
          >
            {product.related.length === 0 && extra.length === 0 ? (
              <p className="text-fg-muted">None yet. Search above to find products.</p>
            ) : (
              <fieldset className="flex flex-col gap-1">
                <legend className="sr-only">Related products</legend>
                {[...product.related, ...extra].map((related) => (
                  <Checkbox
                    key={related.id}
                    label={`${related.name} · ${STATUS_LABELS[related.status] ?? related.status}`}
                    name="product_ids"
                    value={related.id}
                    defaultChecked={chosen.has(related.id)}
                  />
                ))}
              </fieldset>
            )}
          </ActionForm>
        </>
      ) : product.related.length === 0 ? (
        <p className="text-fg-muted">None.</p>
      ) : (
        <ul className="list-disc pl-5">
          {product.related.map((related) => (
            <li key={related.id}>{related.name}</li>
          ))}
        </ul>
      )}
    </Section>
  );
}
