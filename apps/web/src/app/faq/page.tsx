import { Skeleton } from "@repo/ui";
import type { Metadata } from "next";
import { connection } from "next/server";
import { Suspense, type ReactNode } from "react";

import { JsonLd } from "@/components/json-ld";
import { RichText } from "@/components/rich-text";
import { env } from "@/env";
import { getFaqs } from "@/lib/content";
import { plainText } from "@/lib/seo";

export const metadata: Metadata = {
  title: "Questions and answers",
  description: `Answers about ${env.BRAND_NAME} orders, personalisation, delivery, returns and care.`,
  alternates: { canonical: "/faq" },
};

async function Topics(): Promise<ReactNode> {
  await connection();
  const { topics } = await getFaqs();
  if (topics.length === 0) {
    return <p className="text-lg text-fg-muted">Questions and answers will appear here soon.</p>;
  }
  return (
    <>
      {topics.map((topic, index) => (
        <section
          key={topic.topic}
          aria-labelledby={`topic-${String(index)}`}
          className="flex flex-col gap-4"
        >
          <h2 id={`topic-${String(index)}`} className="text-2xl">
            {topic.topic}
          </h2>
          <div className="flex flex-col divide-y divide-border border-y border-border">
            {topic.questions.map((faq) => (
              <details key={faq.question} className="group py-4">
                <summary className="flex min-h-11 cursor-pointer items-center text-lg">
                  {faq.question}
                </summary>
                <RichText nodes={faq.answer} className="flex flex-col gap-3 pt-2 text-fg-muted" />
              </details>
            ))}
          </div>
        </section>
      ))}
      <JsonLd
        data={{
          "@context": "https://schema.org",
          "@type": "FAQPage",
          mainEntity: topics.flatMap((topic) =>
            topic.questions.map((faq) => ({
              "@type": "Question",
              name: faq.question,
              acceptedAnswer: { "@type": "Answer", text: plainText(faq.answer) },
            })),
          ),
        }}
      />
    </>
  );
}

export default function FaqRoute(): ReactNode {
  return (
    <main id="main" className="mx-auto flex max-w-3xl flex-col gap-12 px-6 pt-6 pb-10 sm:pb-14">
      <header className="flex flex-col gap-4">
        <h1 className="text-4xl sm:text-5xl">Questions and answers</h1>
      </header>
      <Suspense
        fallback={
          <div aria-busy="true" className="flex flex-col gap-4">
            <p className="sr-only" role="status">
              Loading questions
            </p>
            {[0, 1, 2, 3].map((key) => (
              <Skeleton key={key} className="h-12 w-full" />
            ))}
          </div>
        }
      >
        <Topics />
      </Suspense>
    </main>
  );
}
