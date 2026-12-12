import { csrfToken } from "@repo/auth";
import { Input } from "@repo/ui";
import type { Metadata } from "next";
import Image from "next/image";
import Link from "next/link";
import { notFound } from "next/navigation";
import type { ReactNode } from "react";

import { ActionForm } from "@/components/action-form";
import { PageHeader, Section } from "@/components/page-header";
import { adminApi, must, requirePermission } from "@/lib/admin-api";
import { authConfig } from "@/lib/auth";

import { deleteBanner, removeBannerImage, setBannerImage, updateBanner } from "../../actions.ts";
import { BannerFields } from "../banner-fields.tsx";
import { PLACEMENTS } from "../placements.ts";

export const metadata: Metadata = { title: "Banner" };

interface Props {
  readonly params: Promise<{ id: string }>;
}

export default async function BannerPage({ params }: Props): Promise<ReactNode> {
  await requirePermission("banners:manage");
  const { id } = await params;
  const banners = await must((await adminApi()).GET("/admin/marketing/banners"));
  const banner = banners.find((b) => b.id === id);
  if (banner === undefined) notFound();
  const csrf = await csrfToken(authConfig);
  return (
    <main id="main" className="mx-auto flex w-full max-w-6xl flex-col gap-10 px-6 py-12">
      <PageHeader
        back={<Link href="/marketing/banners">← Banners</Link>}
        title={banner.title}
        description={PLACEMENTS[banner.placement]}
      />
      <Section id="details" title="Details">
        <ActionForm action={updateBanner.bind(null, banner.id)} csrf={csrf} submitLabel="Save">
          <input type="hidden" name="version" value={banner.updated_at} />
          <BannerFields banner={banner} />
        </ActionForm>
      </Section>
      <Section
        id="image"
        title="Image"
        description="JPEG, PNG or WebP up to 15 MB; wide images (at least 1600 pixels) look best."
      >
        {banner.image_url === null ? null : (
          <figure className="flex flex-col gap-2">
            <Image
              src={banner.image_url}
              alt={banner.image_alt ?? ""}
              width={640}
              height={320}
              unoptimized
              className="h-auto max-h-72 w-auto self-start border border-border object-contain"
            />
            <figcaption className="text-sm text-fg-muted">Alt text: {banner.image_alt}</figcaption>
          </figure>
        )}
        <ActionForm
          action={setBannerImage.bind(null, banner.id)}
          csrf={csrf}
          submitLabel={banner.image_url === null ? "Upload image" : "Replace image"}
          variant="secondary"
        >
          <input
            type="file"
            name="image"
            accept="image/jpeg,image/png,image/webp"
            aria-label="Image file"
            required
          />
          <Input
            label="Alt text"
            name="alt_text"
            maxLength={300}
            hint="What the image shows, for people who cannot see it."
            defaultValue={banner.image_alt ?? ""}
            required
          />
        </ActionForm>
        {banner.image_url === null ? null : (
          <ActionForm
            action={removeBannerImage.bind(null, banner.id)}
            csrf={csrf}
            submitLabel="Remove image"
            variant="ghost"
          />
        )}
      </Section>
      <Section
        id="delete"
        title="Delete"
        description="A banner on the homepage must be removed from it first."
      >
        <ActionForm
          action={deleteBanner.bind(null, banner.id)}
          csrf={csrf}
          submitLabel="Delete banner"
          variant="secondary"
          confirm={`Delete “${banner.title}”?`}
        />
      </Section>
    </main>
  );
}
