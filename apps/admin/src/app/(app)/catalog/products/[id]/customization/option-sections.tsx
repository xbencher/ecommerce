import { Badge, Checkbox, Input, Select } from "@repo/ui";
import type { ReactNode } from "react";

import { ActionForm } from "@/components/action-form";
import { SortableList } from "@/components/sortable-list";
import { Thumbnail } from "@/components/thumbnail";
import type { Schemas } from "@/lib/admin-api";
import { APPLIES_TO, CHARSETS, FONT_FAMILIES, KINDS, takesValues } from "@/lib/customization-form";
import { toRupees } from "@/lib/money-input";

import { displayPrice } from "../../routes.ts";
import {
  createOption,
  createValue,
  deleteOption,
  deleteValue,
  reorderOptions,
  reorderValues,
  updateOption,
  updateValue,
  uploadSwatch,
} from "./actions.ts";

type Option = Schemas["OptionAdminOut"];
type Value = Schemas["ValueAdminOut"];
type Zone = Schemas["Zone"];

const MONEY_PATTERN = "[0-9,]+(\\.[0-9]{1,2})?";
const KIND_LABELS: ReadonlyMap<string, string> = new Map(KINDS.map((k) => [k.value, k.label]));
const FONTS = FONT_FAMILIES.map((family) => ({ value: family, label: family }));

/** What the signed-in admin may change on this page. */
export interface BuilderRights {
  readonly manage: boolean;
  readonly pricing: boolean;
}

interface Shared {
  readonly productId: string;
  readonly csrf: string;
  readonly rights: BuilderRights;
  readonly currency: string;
  readonly zones: readonly Zone[];
}

function PriceField({
  value,
  editable,
  currency,
}: {
  readonly value: number;
  readonly editable: boolean;
  readonly currency: string;
}): ReactNode {
  if (!editable) {
    // Not an input, so no price is sent and the API's pricing check is never hit.
    return (
      <p className="flex flex-col gap-1">
        <span className="label-caps text-fg-muted">Extra price</span>
        <span className="tabular-nums">{displayPrice(value, currency)}</span>
      </p>
    );
  }
  return (
    <Input
      label="Extra price (₹)"
      name="price"
      inputMode="decimal"
      pattern={MONEY_PATTERN}
      defaultValue={value === 0 ? "" : toRupees(value)}
      hint="Added to the base price when chosen. Empty for no extra."
    />
  );
}

function LeadDays({ value }: { readonly value: number }): ReactNode {
  return (
    <Input
      label="Extra days"
      name="lead_days"
      inputMode="numeric"
      required
      defaultValue={String(value)}
      hint="Added to production time when chosen."
    />
  );
}

function ZoneChoices({
  zones,
  chosen,
}: {
  readonly zones: readonly Zone[];
  readonly chosen: readonly string[];
}): ReactNode {
  if (zones.length === 0) {
    return <p className="text-fg-muted">Add zones to the mockup first.</p>;
  }
  return (
    <fieldset className="flex flex-col gap-1">
      <legend className="label-caps mb-1">Zones</legend>
      {zones.map((zone) => (
        <Checkbox
          key={zone.id}
          name="zone_ids"
          value={zone.id}
          label={`${zone.label} (${zone.side}, ${zone.methods.join(" + ")})`}
          defaultChecked={chosen.includes(zone.id)}
        />
      ))}
    </fieldset>
  );
}

function RuleFields({
  kind,
  rules,
  zones,
}: {
  readonly kind: string;
  readonly rules: Schemas["OptionRules"] | null;
  readonly zones: readonly Zone[];
}): ReactNode {
  const image = rules?.image ?? null;
  const text = rules?.text ?? null;
  switch (kind) {
    case "color":
      return (
        <Select
          label="Colours"
          name="applies_to"
          options={APPLIES_TO}
          defaultValue={rules?.color?.applies_to ?? "base"}
        />
      );
    case "image":
      return (
        <div className="grid gap-4 sm:grid-cols-2">
          <ZoneChoices zones={zones} chosen={image?.zone_ids ?? []} />
          <Input
            label="Images per zone"
            name="max_images"
            inputMode="numeric"
            defaultValue={String(image?.max_images ?? 1)}
            hint="1–4."
          />
        </div>
      );
    case "text":
      return (
        <div className="grid gap-4 sm:grid-cols-2">
          <ZoneChoices zones={zones} chosen={text?.zone_ids ?? []} />
          <div className="flex flex-col gap-4">
            <Select
              label="Allowed characters"
              name="charset"
              options={CHARSETS}
              defaultValue={text?.charset ?? "monogram"}
            />
            <Input
              label="Most characters"
              name="max_length"
              inputMode="numeric"
              defaultValue={String(text?.max_length ?? 3)}
              hint="1–60."
            />
            <Input
              label="Most lines"
              name="max_lines"
              inputMode="numeric"
              defaultValue={String(text?.max_lines ?? 1)}
              hint="1–3."
            />
            <Checkbox
              name="uppercase"
              label="Capitalise what the customer types"
              defaultChecked={text?.uppercase ?? false}
            />
          </div>
        </div>
      );
    default:
      return null;
  }
}

/** Every kind's settings at once (the kind is chosen in the same form); each kind reads its own. */
function NewOptionRules({ zones }: { readonly zones: readonly Zone[] }): ReactNode {
  return (
    <fieldset className="flex flex-col gap-4 border border-border p-4">
      <legend className="label-caps px-1">Settings for colour, image and text options</legend>
      <Select label="Colours (colour options)" name="applies_to" options={APPLIES_TO} />
      <ZoneChoices zones={zones} chosen={[]} />
      <div className="grid gap-4 sm:grid-cols-2">
        <Input
          label="Images per zone (image options)"
          name="max_images"
          inputMode="numeric"
          defaultValue="1"
          hint="1–4."
        />
        <Select
          label="Allowed characters (text options)"
          name="charset"
          options={CHARSETS}
          defaultValue="monogram"
        />
        <Input
          label="Most characters (text options)"
          name="max_length"
          inputMode="numeric"
          defaultValue="3"
          hint="1–60."
        />
        <Input
          label="Most lines (text options)"
          name="max_lines"
          inputMode="numeric"
          defaultValue="1"
          hint="1–3."
        />
      </div>
      <Checkbox name="uppercase" label="Capitalise what the customer types (text options)" />
    </fieldset>
  );
}

// ---------------------------------------------------------------- values

function ValueFields({
  kind,
  value,
  currency,
  pricing,
}: {
  readonly kind: string;
  readonly value: Value | null;
  readonly currency: string;
  readonly pricing: boolean;
}): ReactNode {
  return (
    <>
      <div className="grid gap-4 sm:grid-cols-2">
        <Input label="Name" name="label" required maxLength={120} defaultValue={value?.label} />
        {kind === "font" ? (
          <Select
            label="Font"
            name="font_family"
            options={FONTS}
            required
            defaultValue={value?.font_family ?? FONT_FAMILIES[0]}
          />
        ) : (
          <Input
            label="Colour (#RRGGBB)"
            name="hex_color"
            pattern="#[0-9A-Fa-f]{6}"
            maxLength={7}
            defaultValue={value?.hex_color ?? ""}
            hint={kind === "color" ? "Shown as the swatch." : "Optional: tints the preview."}
          />
        )}
      </div>
      <div className="grid gap-4 sm:grid-cols-2">
        <PriceField
          value={value?.price_modifier_minor ?? 0}
          editable={pricing}
          currency={currency}
        />
        <LeadDays value={value?.lead_time_modifier_days ?? 0} />
      </div>
      <Checkbox
        name="is_active"
        label="Offered to customers"
        defaultChecked={value?.is_active ?? true}
      />
    </>
  );
}

function ValueCard({
  option,
  value,
  shared,
}: {
  readonly option: Option;
  readonly value: Value;
  readonly shared: Shared;
}): ReactNode {
  const { productId, csrf, rights, currency } = shared;
  return (
    <li className="flex gap-4 border border-border p-4">
      {value.swatch_url !== null ? (
        <Thumbnail src={value.swatch_url} alt="" size={56} />
      ) : (
        <svg
          aria-hidden="true"
          viewBox="0 0 56 56"
          className="size-14 shrink-0 border border-border"
        >
          <rect width="56" height="56" fill={value.hex_color ?? "transparent"} />
        </svg>
      )}
      <div className="flex min-w-0 flex-1 flex-col gap-3">
        <p className="flex flex-wrap items-center gap-2">
          <span>{value.label}</span>
          <code className="text-sm text-fg-muted">{value.code}</code>
          {value.font_family === null ? null : <Badge>{value.font_family}</Badge>}
          {value.is_active ? null : <Badge>Hidden</Badge>}
          {value.price_modifier_minor === 0 ? null : (
            <span className="text-sm tabular-nums">
              +{displayPrice(value.price_modifier_minor, currency)}
            </span>
          )}
        </p>
        {rights.manage ? (
          <details>
            <summary className="min-h-11 cursor-pointer content-center">Edit {value.label}</summary>
            <div className="flex flex-col gap-4 pt-3">
              <ActionForm
                action={updateValue.bind(null, productId, value.id)}
                csrf={csrf}
                submitLabel="Save value"
                variant="secondary"
              >
                <input type="hidden" name="expected_updated_at" value={value.updated_at} />
                <ValueFields
                  kind={option.kind}
                  value={value}
                  currency={currency}
                  pricing={rights.pricing}
                />
              </ActionForm>
              {option.kind === "font" ? null : (
                <ActionForm
                  action={uploadSwatch.bind(null, productId, value.id)}
                  csrf={csrf}
                  submitLabel="Upload swatch"
                  variant="secondary"
                  resetOnSuccess
                >
                  <label className="flex flex-col gap-2">
                    <span className="label-caps">Swatch or texture image</span>
                    <input
                      type="file"
                      name="image"
                      required
                      accept="image/jpeg,image/png,image/webp"
                      className="min-h-11 border border-border-strong bg-bg p-2"
                    />
                  </label>
                </ActionForm>
              )}
              <ActionForm
                action={deleteValue.bind(null, productId, value.id)}
                csrf={csrf}
                submitLabel={`Remove ${value.label}`}
                variant="ghost"
                confirm={`Remove ${value.label}? Saved designs using it will ask for a new choice.`}
              />
            </div>
          </details>
        ) : null}
      </div>
    </li>
  );
}

// ---------------------------------------------------------------- options

function OptionCard({
  option,
  shared,
}: {
  readonly option: Option;
  readonly shared: Shared;
}): ReactNode {
  const { productId, csrf, rights, currency, zones } = shared;
  const values = option.values;
  return (
    <li className="flex flex-col gap-4 border border-border p-5">
      <div className="flex flex-wrap items-center gap-3">
        <h3 className="text-xl">{option.label}</h3>
        <Badge>{KIND_LABELS.get(option.kind) ?? option.kind}</Badge>
        <code className="text-sm text-fg-muted">{option.code}</code>
        {option.is_required ? <Badge tone="accent">Required</Badge> : null}
        {option.price_modifier_minor === 0 ? null : (
          <span className="tabular-nums">
            +{displayPrice(option.price_modifier_minor, currency)}
          </span>
        )}
      </div>
      {option.help_text === null ? null : <p className="text-fg-muted">{option.help_text}</p>}

      {rights.manage ? (
        <details>
          <summary className="min-h-11 cursor-pointer content-center">Edit {option.label}</summary>
          <div className="flex flex-col gap-4 pt-3">
            <ActionForm
              action={updateOption.bind(null, productId, option.id, option.kind)}
              csrf={csrf}
              submitLabel="Save option"
              variant="secondary"
            >
              <input type="hidden" name="expected_updated_at" value={option.updated_at} />
              <OptionFields
                option={option}
                kind={option.kind}
                currency={currency}
                pricing={rights.pricing}
                zones={zones}
              />
            </ActionForm>
            <ActionForm
              action={deleteOption.bind(null, productId, option.id)}
              csrf={csrf}
              submitLabel={`Remove ${option.label}`}
              variant="ghost"
              confirm={`Remove ${option.label} and its values? Saved designs using it will ask for a new choice.`}
            />
          </div>
        </details>
      ) : null}

      {takesValues(option.kind) ? (
        <div className="flex flex-col gap-3">
          <h4 className="label-caps">Choices</h4>
          {values.length === 0 ? (
            <p className="text-fg-muted">No choices yet: customers cannot pick this option.</p>
          ) : (
            <ul className="grid gap-3 lg:grid-cols-2">
              {values.map((value) => (
                <ValueCard key={value.id} option={option} value={value} shared={shared} />
              ))}
            </ul>
          )}
          {rights.manage && values.length > 1 ? (
            <SortableList
              label={`${option.label} choices`}
              csrf={csrf}
              action={reorderValues.bind(null, productId, option.id)}
              items={values.map((value) => ({
                id: value.id,
                label: value.label,
                content: <span>{value.label}</span>,
              }))}
            />
          ) : null}
          {rights.manage ? (
            <details>
              <summary className="min-h-11 cursor-pointer content-center">
                Add a choice to {option.label}
              </summary>
              <div className="pt-3">
                <ActionForm
                  action={createValue.bind(null, productId, option.id)}
                  csrf={csrf}
                  submitLabel="Add choice"
                  resetOnSuccess
                >
                  <Input
                    label="Code"
                    name="code"
                    required
                    maxLength={64}
                    pattern="[a-z0-9]+(-[a-z0-9]+)*"
                    hint="Lower-case letters, digits and hyphens, e.g. antique-gold. Fixed once created."
                  />
                  <ValueFields
                    kind={option.kind}
                    value={null}
                    currency={currency}
                    pricing={rights.pricing}
                  />
                </ActionForm>
              </div>
            </details>
          ) : null}
        </div>
      ) : null}
    </li>
  );
}

function OptionFields({
  option,
  kind,
  currency,
  pricing,
  zones,
}: {
  readonly option: Option | null;
  readonly kind: string | null;
  readonly currency: string;
  readonly pricing: boolean;
  readonly zones: readonly Zone[];
}): ReactNode {
  return (
    <>
      <div className="grid gap-4 sm:grid-cols-2">
        <Input label="Name" name="label" required maxLength={120} defaultValue={option?.label} />
        <Input
          label="Help for customers"
          name="help_text"
          maxLength={300}
          defaultValue={option?.help_text ?? ""}
        />
      </div>
      <div className="grid gap-4 sm:grid-cols-3">
        <PriceField
          value={option?.price_modifier_minor ?? 0}
          editable={pricing}
          currency={currency}
        />
        <LeadDays value={option?.lead_time_modifier_days ?? 0} />
        <Checkbox
          name="is_required"
          label="Customers must choose this"
          defaultChecked={option?.is_required ?? false}
        />
      </div>
      {kind === null ? (
        <NewOptionRules zones={zones} />
      ) : (
        <RuleFields kind={kind} rules={option?.rules ?? null} zones={zones} />
      )}
    </>
  );
}

export function OptionsSection({
  options,
  shared,
}: {
  readonly options: readonly Option[];
  readonly shared: Shared;
}): ReactNode {
  const { productId, csrf, rights, currency, zones } = shared;
  return (
    <>
      {options.length === 0 ? (
        <p className="text-fg-muted">No options yet. Add the steps customers go through.</p>
      ) : (
        <ol className="flex flex-col gap-6">
          {options.map((option) => (
            <OptionCard key={option.id} option={option} shared={shared} />
          ))}
        </ol>
      )}
      {rights.manage && options.length > 1 ? (
        <SortableList
          label="Options"
          csrf={csrf}
          action={reorderOptions.bind(null, productId)}
          items={options.map((option) => ({
            id: option.id,
            label: option.label,
            content: (
              <span>
                {option.label} · {KIND_LABELS.get(option.kind) ?? option.kind}
              </span>
            ),
          }))}
        />
      ) : null}
      {rights.manage ? (
        <details className="border border-border p-5">
          <summary className="min-h-11 cursor-pointer content-center text-xl">
            Add an option
          </summary>
          <div className="pt-4">
            <ActionForm
              action={createOption.bind(null, productId)}
              csrf={csrf}
              submitLabel="Add option"
              resetOnSuccess
            >
              <div className="grid gap-4 sm:grid-cols-2">
                <Select label="Kind" name="kind" options={KINDS} required defaultValue="color" />
                <Input
                  label="Code"
                  name="code"
                  required
                  maxLength={64}
                  pattern="[a-z0-9]+(-[a-z0-9]+)*"
                  hint="Lower-case letters, digits and hyphens, e.g. thread-colour. Fixed once created."
                />
              </div>
              <OptionFields
                option={null}
                kind={null}
                currency={currency}
                pricing={rights.pricing}
                zones={zones}
              />
            </ActionForm>
          </div>
        </details>
      ) : null}
    </>
  );
}
