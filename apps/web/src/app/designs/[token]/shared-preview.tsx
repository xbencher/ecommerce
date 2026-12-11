"use client";

import { Button } from "@repo/ui";
import dynamic from "next/dynamic";
import Image from "next/image";
import { useCallback, useState, type ReactNode } from "react";

import type { Customizer, DesignState } from "@/lib/design";

const DesignCanvas = dynamic(() => import("@/components/design-canvas"), { ssr: false });

/** A shared design, read-only: the same preview as the customizer, without zone outlines. */
export function SharedPreview({
  customizer,
  state,
  fonts,
}: {
  readonly customizer: Customizer;
  readonly state: DesignState;
  readonly fonts: Readonly<Record<string, string>>;
}): ReactNode {
  const [side, setSide] = useState<"front" | "back">("front");
  const [ready, setReady] = useState(false);
  const onReady = useCallback(() => {
    setReady(true);
  }, []);
  return (
    <div className="flex flex-col gap-3">
      {customizer.back === null ? null : (
        <div role="group" aria-label="View" className="flex gap-2">
          {(["front", "back"] satisfies ("front" | "back")[]).map((view) => (
            <Button
              key={view}
              type="button"
              variant={side === view ? "primary" : "secondary"}
              aria-pressed={side === view}
              onClick={() => {
                setSide(view);
              }}
            >
              {view === "front" ? "Front" : "Back"}
            </Button>
          ))}
        </div>
      )}
      <div className="grid border border-border bg-surface">
        {ready ? null : (
          <Image
            src={customizer.front.url}
            alt={customizer.name}
            width={customizer.front.width}
            height={customizer.front.height}
            preload
            sizes="(min-width: 1024px) 55vw, 100vw"
            className="col-start-1 row-start-1 block h-auto w-full"
          />
        )}
        <div className="col-start-1 row-start-1">
          <DesignCanvas
            customizer={customizer}
            state={state}
            side={side}
            fonts={fonts}
            zoom={1}
            showZones={false}
            onReady={onReady}
          />
        </div>
      </div>
    </div>
  );
}
