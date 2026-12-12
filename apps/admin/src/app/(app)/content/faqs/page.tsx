import { csrfToken } from "@repo/auth";
import { Badge, Checkbox, Input, Textarea } from "@repo/ui";
import type { Metadata } from "next";
import Link from "next/link";
import type { ReactNode } from "react";

import { ActionForm } from "@/components/action-form";
import { EmptyState, PageHeader, Section } from "@/components/page-header";
import { SortableList } from "@/components/sortable-list";
import { adminApi, must, requirePermission, type Schemas } from "@/lib/admin-api";
import { authConfig } from "@/lib/auth";

import { createFaq, deleteFaq, reorderFaqs, updateFaq } from "../actions.ts";

export const metadata: Metadata = { title: "FAQs" };

function FaqFields({ faq }: { readonly faq?: Schemas["FaqOut"] }): ReactNode {
  return (
    <>
      <div className="grid gap-4 md:grid-cols-[1fr_2fr]">
        <Input
          label="Topic"
          name="topic"
          maxLength={60}
          hint="Lowercase, e.g. care, delivery, personalisation."
          defaultValue={faq?.topic ?? ""}
          required
        />
        <Input
          label="Question"
          name="question"
          maxLength={300}
          defaultValue={faq?.question ?? ""}
          required
        />
      </div>
      <Textarea
        label="Answer"
        name="answer"
        rows={4}
        maxLength={20_000}
        hint="Markdown, as on pages."
        defaultValue={faq?.answer ?? ""}
        required
      />
      <Checkbox label="Published" name="is_published" defaultChecked={faq?.is_published ?? false} />
    </>
  );
}

export default async function FaqsPage(): Promise<ReactNode> {
  await requirePermission("cms:manage");
  const faqs = await must((await adminApi()).GET("/admin/content/faqs"));
  const csrf = await csrfToken(authConfig);
  const topics = new Map<string, Schemas["FaqOut"][]>();
  for (const faq of faqs) topics.set(faq.topic, [...(topics.get(faq.topic) ?? []), faq]);
  return (
    <main id="main" className="mx-auto flex w-full max-w-6xl flex-col gap-10 px-6 py-12">
      <PageHeader
        back={<Link href="/content">← Content</Link>}
        title="FAQs"
        description="Only published questions show on the storefront's FAQ page."
      />
      {topics.size === 0 ? <EmptyState title="No questions yet" /> : null}
      {[...topics].map(([topic, questions]) => (
        <Section key={topic} id={`topic-${topic}`} title={topic}>
          <SortableList
            label={`Questions about ${topic}`}
            action={reorderFaqs}
            csrf={csrf}
            hiddenFields={{ topic }}
            items={questions.map((faq) => ({
              id: faq.id,
              label: faq.question,
              content: (
                <details className="flex flex-col gap-4">
                  <summary className="cursor-pointer">
                    {faq.question} {faq.is_published ? null : <Badge>Draft</Badge>}
                  </summary>
                  <div className="flex flex-col gap-4 pt-4">
                    <ActionForm
                      action={updateFaq.bind(null, faq.id)}
                      csrf={csrf}
                      submitLabel="Save"
                    >
                      <input type="hidden" name="version" value={faq.updated_at} />
                      <FaqFields faq={faq} />
                    </ActionForm>
                    <ActionForm
                      action={deleteFaq.bind(null, faq.id)}
                      csrf={csrf}
                      submitLabel="Delete question"
                      variant="ghost"
                      confirm="Delete this question?"
                    />
                  </div>
                </details>
              ),
            }))}
          />
        </Section>
      ))}
      <Section id="new" title="Add a question">
        <ActionForm action={createFaq} csrf={csrf} submitLabel="Add question" resetOnSuccess>
          <FaqFields />
        </ActionForm>
      </Section>
    </main>
  );
}
