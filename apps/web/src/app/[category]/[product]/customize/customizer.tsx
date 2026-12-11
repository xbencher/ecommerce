"use client";

import Image from "next/image";
import { lazy, Suspense, type ReactNode } from "react";

import type { Customizer as CustomizerData } from "@/lib/design";

import type { CustomizerProps } from "./editor.tsx";
import { useSession } from "./session.tsx";

/**
 * The customizer's first paint: the mockup (the page's LCP) and a status line, rendered on the
 * server. The editor itself — steps, quoting, uploads, the canvas — is a separate chunk fetched
 * after hydration, so it never weighs on the page's first-load JavaScript.
 */
const Editor = lazy(() => import("./editor.tsx"));

export type { CustomizerProps };

/** Until the visitor's session data arrives: the mockup (the page's LCP) and a placeholder. */
function Waiting({ data }: { readonly data: CustomizerData }): ReactNode {
  return (
    <div className="grid gap-10 lg:grid-cols-[minmax(0,11fr)_minmax(0,9fr)] lg:gap-16">
      <div className="flex flex-col gap-3">
        <div className="min-h-11" />
        <div className="border border-border bg-surface">
          <Image
            src={data.front.url}
            alt={`${data.name}, ready to personalise`}
            width={data.front.width}
            height={data.front.height}
            preload
            sizes="(min-width: 1024px) 55vw, 100vw"
            className="block h-auto w-full"
          />
        </div>
      </div>
      <p role="status" className="text-fg-muted">
        Preparing your customiser…
      </p>
    </div>
  );
}

export function Customizer(props: CustomizerProps): ReactNode {
  const session = useSession();
  const waiting = <Waiting data={props.data} />;
  if (session === null) return waiting;
  return (
    <Suspense fallback={waiting}>
      <Editor {...props} session={session} />
    </Suspense>
  );
}
