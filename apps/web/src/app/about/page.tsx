import type { Metadata } from "next";
import Link from "next/link";
import { Fragment, type ReactNode } from "react";

import { env } from "@/env";

export const metadata: Metadata = {
  title: "About us",
  description: `${env.BRAND_NAME} makes bandanas, mufflers, handbags and T-shirts in small runs, ready to wear or personalised in our atelier.`,
  alternates: { canonical: "/about" },
};

const VALUES = [
  {
    title: "Small runs",
    body: "We cut and print in small batches, so nothing sits in a warehouse and every piece gets a second look before it ships.",
  },
  {
    title: "Made to be yours",
    body: "Most pieces can carry your initials, a message or your own artwork, placed and previewed before you order.",
  },
  {
    title: "Materials first",
    body: "Silk twill, cashmere, calf leather and organic cotton jersey, chosen for how they feel on day one and in year five.",
  },
  {
    title: "Looked after",
    body: "Clear care notes with every order, and an atelier that will repair, re-roll or recondition what you bought from us.",
  },
] as const;

function RisingWords({ text }: { readonly text: string }): ReactNode {
  // The space sits between the clipped lines: inside an inline-block it would collapse.
  return text.split(/\s+/u).map((word, index) => (
    // Words can repeat, so the position is part of the key.
    <Fragment key={`${String(index)}-${word}`}>
      <span className="ui-line">
        <span className="ui-word">{word}</span>
      </span>{" "}
    </Fragment>
  ));
}

export default function AboutPage(): ReactNode {
  return (
    <main
      id="main"
      className="mx-auto flex max-w-7xl flex-col gap-28 px-6 pt-6 pb-16 sm:gap-36 sm:pb-28"
    >
      <section aria-labelledby="about" className="flex max-w-5xl flex-col gap-8">
        <p className="ui-fade-in label-caps text-fg-muted">About {env.BRAND_NAME}</p>
        <h1 id="about" className="text-5xl font-semibold tracking-tighter sm:text-7xl">
          <RisingWords text="Everyday pieces, made in small runs and" />
          <span className="ui-line">
            <span className="ui-word text-primary">made yours.</span>
          </span>
        </h1>
        <p className="ui-fade-in max-w-2xl text-xl text-fg-muted [--fade-delay:500ms]">
          {env.BRAND_NAME} started with a single silk bandana and a question: why can&apos;t the
          things we wear every day be as personal as the people wearing them? Today we make
          bandanas, mufflers, handbags and T-shirts, each one ready to wear or finished to order.
        </p>
      </section>

      <section aria-labelledby="values" className="flex flex-col gap-12">
        <h2 id="values" data-reveal="rise" className="max-w-2xl text-4xl sm:text-5xl">
          What we care about
        </h2>
        <ol data-reveal-stagger className="grid gap-x-10 gap-y-12 sm:grid-cols-2">
          {VALUES.map((value, index) => (
            <li
              key={value.title}
              data-reveal="rise"
              className="flex flex-col gap-3 border-t border-border-subtle pt-6"
            >
              <span aria-hidden="true" className="text-sm text-primary tabular-nums">
                {String(index + 1).padStart(2, "0")}
              </span>
              <h3 className="text-2xl">{value.title}</h3>
              <p className="max-w-md text-fg-muted">{value.body}</p>
            </li>
          ))}
        </ol>
      </section>

      <section
        aria-labelledby="visit"
        data-reveal="rise"
        className="flex flex-col items-start gap-6 rounded-3xl bg-primary p-10 text-on-primary sm:p-16"
      >
        <h2 id="visit" className="max-w-2xl text-4xl sm:text-5xl">
          Find something to make your own.
        </h2>
        <div className="flex flex-wrap gap-3">
          <Link
            href="/#collections"
            className="inline-flex min-h-11 items-center rounded-full bg-surface px-6 font-medium text-fg no-underline transition-transform duration-base ease-standard motion-safe:hover:scale-105"
          >
            Shop the collection
          </Link>
          <Link href="/faq" className="inline-flex min-h-11 items-center text-on-primary">
            Questions and answers
          </Link>
        </div>
      </section>
    </main>
  );
}
