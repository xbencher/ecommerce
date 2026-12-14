import { csrfToken } from "@repo/auth";
import { buttonClassName } from "@repo/ui";
import type { Metadata } from "next";
import Link from "next/link";
import type { ReactNode } from "react";

import { authConfig } from "@/lib/auth";
import { bagTotals } from "@/components/order-summary";
import { StreamedRegion } from "@/components/streamed-region";
import { getBag } from "@/lib/bag";

import { BagView } from "./bag-view.tsx";

export const metadata: Metadata = { title: "Your bag", robots: { index: false, follow: false } };

async function BagContent(): Promise<ReactNode> {
  const bag = await getBag();
  const csrf = await csrfToken(authConfig);
  return bag === null || bag.lines.length === 0 ? (
    <div className="flex flex-col items-start gap-6">
      <p className="text-fg-muted">Your bag is empty.</p>
      <Link href="/" className={buttonClassName({ variant: "primary" })}>
        Explore the collection
      </Link>
    </div>
  ) : (
    <BagView bag={bag} totals={bagTotals(bag.totals)} csrf={csrf} />
  );
}

export default function BagPage(): ReactNode {
  return (
    <main id="main" className="mx-auto flex max-w-6xl flex-col gap-10 px-6 pt-6 pb-10 sm:pb-14">
      <h1 className="text-4xl sm:text-5xl">Your bag</h1>
      <StreamedRegion label="Loading your bag">
        <BagContent />
      </StreamedRegion>
    </main>
  );
}
