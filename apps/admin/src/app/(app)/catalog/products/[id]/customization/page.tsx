import { csrfToken } from "@repo/auth";
import { Badge, Checkbox, Input } from "@repo/ui";
import type { Metadata } from "next";
import Link from "next/link";
import type { ReactNode } from "react";

import { ActionForm } from "@/components/action-form";
import { EmptyState, PageHeader, Section } from "@/components/page-header";
import { Thumbnail } from "@/components/thumbnail";
import { adminApi, can, must, requirePermission, type Schemas } from "@/lib/admin-api";
import { authConfig } from "@/lib/auth";
import type { ZoneInput } from "@/lib/customization-form";

import { productPage } from "../../routes.ts";
import { removeBack, saveZones, updateSettings, uploadMockup } from "./actions.ts";
import { OptionsSection, type BuilderRights } from "./option-sections.tsx";
import { ZonesEditor } from "./zones-editor.tsx";

interface Props {
  readonly params: Promise<{ id: string }>;
}

type Template = Schemas["TemplateAdminOut"];

async function loadProduct(id: string): Promise<Schemas["ProductDetail"]> {
  const api = await adminApi();
  return must(
    api.GET("/admin/catalog/products/{product_id}", { params: { path: { product_id: id } } }),
  );
}

export async function generateMetadata({ params }: Props): Promise<Metadata> {
  return { title: `Customisation · ${(await loadProduct((await params).id)).name}` };
}

const MB = 1024 * 1024;

function zoneInput(zone: Schemas["Zone"]): ZoneInput {
  return { ...zone, width_mm: zone.width_mm ?? null, height_mm: zone.height_mm ?? null };
}

function MockupUpload({
  productId,
  side,
  csrf,
  label,
}: {
  readonly productId: string;
  readonly side: "front" | "back";
  readonly csrf: string;
  readonly label: string;
}): ReactNode {
  return (
    <ActionForm
      action={uploadMockup.bind(null, productId, side)}
      csrf={csrf}
      submitLabel={label}
      variant="secondary"
      resetOnSuccess
    >
      <label className="flex flex-col gap-2">
        <span className="label-caps">{side === "front" ? "Front mockup" : "Back mockup"}</span>
        <input
          type="file"
          name="image"
          required
          accept="image/jpeg,image/png,image/webp"
          className="min-h-11 border border-border-strong bg-bg p-2"
        />
      </label>
    </ActionForm>
  );
}

function SettingsSection({
  template,
  productId,
  csrf,
  manage,
}: {
  readonly template: Template;
  readonly productId: string;
  readonly csrf: string;
  readonly manage: boolean;
}): ReactNode {
  if (!manage) {
    return (
      <dl className="grid gap-2 sm:grid-cols-2">
        <dt className="label-caps text-fg-muted">Shown to customers</dt>
        <dd>{template.is_enabled ? "Yes" : "No"}</dd>
        <dt className="label-caps text-fg-muted">Largest upload</dt>
        <dd>{Math.round(template.max_upload_bytes / MB)} MB</dd>
        <dt className="label-caps text-fg-muted">Resolution warning below</dt>
        <dd>{template.min_upload_dpi} DPI</dd>
      </dl>
    );
  }
  return (
    <ActionForm
      action={updateSettings.bind(null, productId)}
      csrf={csrf}
      submitLabel="Save settings"
    >
      <input type="hidden" name="expected_updated_at" value={template.updated_at} />
      <Checkbox
        name="is_enabled"
        label="Show the customiser on the storefront"
        hint="The product must also be marked customisable and be published."
        defaultChecked={template.is_enabled}
      />
      <Checkbox
        name="allow_custom_hex"
        label="Customers may pick any colour, not only the swatches"
        defaultChecked={template.allow_custom_hex}
      />
      <div className="grid gap-4 sm:grid-cols-2">
        <Input
          label="Largest customer image (MB)"
          name="max_upload_mb"
          inputMode="numeric"
          required
          defaultValue={String(Math.round(template.max_upload_bytes / MB))}
          hint="1–25."
        />
        <Input
          label="Warn below (DPI)"
          name="min_upload_dpi"
          inputMode="numeric"
          required
          defaultValue={String(template.min_upload_dpi)}
          hint="Images printing below this resolution get a warning (72–1200)."
        />
      </div>
    </ActionForm>
  );
}

function MockupsSection({
  template,
  productId,
  csrf,
  manage,
}: {
  readonly template: Template;
  readonly productId: string;
  readonly csrf: string;
  readonly manage: boolean;
}): ReactNode {
  const back = template.back;
  return (
    <div className="grid gap-6 sm:grid-cols-2">
      <div className="flex flex-col gap-3">
        <Thumbnail src={template.front.url} alt="Front mockup" size={160} />
        <p className="text-sm text-fg-muted">
          Front · {template.front.width}×{template.front.height}
        </p>
        {manage ? (
          <MockupUpload productId={productId} side="front" csrf={csrf} label="Replace front" />
        ) : null}
      </div>
      <div className="flex flex-col gap-3">
        {back === null ? (
          <p className="text-fg-muted">No back mockup. Add one for back zones.</p>
        ) : (
          <>
            <Thumbnail src={back.url} alt="Back mockup" size={160} />
            <p className="text-sm text-fg-muted">Back</p>
          </>
        )}
        {manage ? (
          <>
            <MockupUpload
              productId={productId}
              side="back"
              csrf={csrf}
              label={back === null ? "Add back" : "Replace back"}
            />
            {back === null ? null : (
              <ActionForm
                action={removeBack.bind(null, productId)}
                csrf={csrf}
                submitLabel="Remove back mockup"
                variant="ghost"
                confirm="Remove the back mockup?"
              >
                <input type="hidden" name="expected_updated_at" value={template.updated_at} />
              </ActionForm>
            )}
          </>
        ) : null}
      </div>
    </div>
  );
}

export default async function CustomizationPage({ params }: Props): Promise<ReactNode> {
  const { id } = await params;
  const profile = await requirePermission("customization:read");
  const api = await adminApi();
  const [product, state, csrf] = await Promise.all([
    loadProduct(id),
    must(
      api.GET("/admin/catalog/products/{product_id}/customization", {
        params: { path: { product_id: id } },
      }),
    ),
    csrfToken(authConfig),
  ]);
  const rights: BuilderRights = {
    manage: can(profile, "customization:manage"),
    pricing: can(profile, "pricing:update"),
  };
  const template = state.template;

  return (
    <main id="main" className="mx-auto flex w-full max-w-5xl flex-col gap-12 px-6 py-12">
      <PageHeader
        title={`Customisation · ${product.name}`}
        description="Mockups, print and embroidery zones, and the options customers choose from."
        back={<Link href={productPage(id)}>← {product.name}</Link>}
        actions={
          template === null ? null : (
            <Badge tone={template.is_enabled ? "accent" : "neutral"}>
              {template.is_enabled ? "Live" : "Hidden"}
            </Badge>
          )
        }
      />

      {product.is_customizable ? null : (
        <p role="status" className="border border-border p-5">
          This product is not marked customisable, so customers will not see these options. Turn it
          on in the product&apos;s details.
        </p>
      )}

      {template === null ? (
        <Section
          id="start"
          title="Start with a mockup"
          description="A plain, front-on photo of the piece on a clean background. Zones and the live preview are drawn on it."
        >
          <EmptyState title="No customisation yet">
            {rights.manage ? (
              <MockupUpload productId={id} side="front" csrf={csrf} label="Upload front mockup" />
            ) : (
              <p className="text-fg-muted">An admin who manages customisation can set it up.</p>
            )}
          </EmptyState>
        </Section>
      ) : (
        <>
          <Section id="settings" title="Settings">
            <SettingsSection
              template={template}
              productId={id}
              csrf={csrf}
              manage={rights.manage}
            />
          </Section>
          <Section
            id="mockups"
            title="Mockups"
            description="JPEG, PNG or WebP up to 15 MB. Front and back must have the same shape."
          >
            <MockupsSection template={template} productId={id} csrf={csrf} manage={rights.manage} />
          </Section>
          <Section
            id="zones"
            title="Zones"
            description="Where customers' images and lettering can go, and how each is made."
          >
            {rights.manage ? (
              <ActionForm action={saveZones.bind(null, id)} csrf={csrf} submitLabel="Save zones">
                <input type="hidden" name="expected_updated_at" value={template.updated_at} />
                <ZonesEditor
                  front={template.front}
                  back={template.back}
                  zones={template.zones.map(zoneInput)}
                />
              </ActionForm>
            ) : (
              <ul className="list-disc pl-5">
                {template.zones.map((zone) => (
                  <li key={zone.id}>
                    {zone.label} ({zone.side}, {zone.methods.join(" + ")})
                  </li>
                ))}
              </ul>
            )}
          </Section>
          <Section
            id="options"
            title="Options"
            description="The customer's steps, in this order. Prices are added to the base price; extra days to production time."
          >
            <OptionsSection
              options={template.options}
              shared={{
                productId: id,
                csrf,
                rights,
                currency: product.currency,
                zones: template.zones,
              }}
            />
          </Section>
        </>
      )}
    </main>
  );
}
