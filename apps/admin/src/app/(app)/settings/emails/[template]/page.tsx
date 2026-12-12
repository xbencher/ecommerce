import type { Metadata } from "next";
import Link from "next/link";
import { notFound } from "next/navigation";
import type { ReactNode } from "react";

import { PageHeader, Section } from "@/components/page-header";
import { adminApi, must, requirePermission } from "@/lib/admin-api";

import { isTemplate, TEMPLATES } from "../../templates.ts";

export const metadata: Metadata = { title: "Email preview" };

interface Props {
  readonly params: Promise<{ template: string }>;
}

export default async function EmailPreviewPage({ params }: Props): Promise<ReactNode> {
  await requirePermission("settings:read");
  const { template } = await params;
  if (!isTemplate(template)) notFound();
  const preview = await must(
    (await adminApi()).GET("/admin/settings/email-templates/{template}", {
      params: { path: { template } },
    }),
  );
  return (
    <main id="main" className="mx-auto flex w-full max-w-6xl flex-col gap-10 px-6 py-12">
      <PageHeader
        back={<Link href="/settings#emails">← Settings</Link>}
        title={TEMPLATES[template]}
        description={`Subject: ${preview.subject}`}
      />
      <Section id="html" title="As most people see it">
        {/* Rendered by the API from escaped templates; sandboxed so nothing in it can run. */}
        <iframe
          title={`${TEMPLATES[template]} email preview`}
          srcDoc={preview.html}
          sandbox=""
          className="h-[36rem] w-full border border-border bg-white"
        />
      </Section>
      <Section id="text" title="Plain-text version">
        <pre className="overflow-x-auto border border-border p-4 font-mono text-sm whitespace-pre-wrap">
          {preview.text}
        </pre>
      </Section>
    </main>
  );
}
