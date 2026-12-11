"use client";

import { Button, Checkbox, Input, Select, cx } from "@repo/ui";
import Image from "next/image";
import { useState, type ReactNode } from "react";

import { fromDraft, toDraft, type ZoneDraft, type ZoneInput } from "@/lib/customization-form";

interface MockupView {
  readonly url: string;
  readonly width: number;
  readonly height: number;
}

export interface ZonesEditorProps {
  readonly front: MockupView;
  readonly back: MockupView | null;
  readonly zones: readonly ZoneInput[];
}

const SIDES = [
  { value: "front", label: "Front" },
  { value: "back", label: "Back" },
] satisfies { value: string; label: string }[];

function sideOf(value: string): "front" | "back" {
  return value === "back" ? "back" : "front";
}

/**
 * Print and embroidery areas, typed in percent of the mockup, drawn live over it. Submitted
 * as one JSON field; the server action and the API validate every zone again.
 */
export function ZonesEditor({ front, back, zones }: ZonesEditorProps): ReactNode {
  const [drafts, setDrafts] = useState<ZoneDraft[]>(() =>
    zones.map((zone, index) => toDraft(zone, `zone-${String(index)}`)),
  );
  const [side, setSide] = useState<"front" | "back">("front");
  const [next, setNext] = useState(zones.length);
  const [selected, setSelected] = useState<string | null>(null);
  const mockup = side === "back" && back !== null ? back : front;

  function change(key: string, patch: Partial<ZoneDraft>): void {
    setDrafts((current) =>
      current.map((draft) => (draft.key === key ? { ...draft, ...patch } : draft)),
    );
  }

  function add(): void {
    const key = `zone-${String(next)}`;
    setNext(next + 1);
    setDrafts((current) => [
      ...current,
      {
        key,
        id: `area-${String(next + 1)}`,
        label: `Area ${String(next + 1)}`,
        side,
        x: "30",
        y: "30",
        width: "40",
        height: "20",
        print: true,
        embroidery: false,
        widthMm: "",
        heightMm: "",
      },
    ]);
    setSelected(key);
  }

  function remove(key: string): void {
    setDrafts((current) => current.filter((draft) => draft.key !== key));
  }

  return (
    <div className="flex flex-col gap-6">
      <input type="hidden" name="zones" value={JSON.stringify(drafts.map(fromDraft))} />
      <div className="grid gap-6 md:grid-cols-[minmax(0,2fr)_minmax(0,3fr)]">
        <div className="flex flex-col gap-3">
          {back === null ? null : (
            <div role="group" aria-label="Mockup side" className="flex gap-2">
              {SIDES.map((option) => (
                <Button
                  key={option.value}
                  type="button"
                  variant={side === option.value ? "primary" : "secondary"}
                  aria-pressed={side === option.value}
                  onClick={() => {
                    setSide(sideOf(option.value));
                  }}
                >
                  {option.label}
                </Button>
              ))}
            </div>
          )}
          <div className="relative w-full border border-border bg-bg-subtle">
            <Image
              src={mockup.url}
              alt={`${side === "back" ? "Back" : "Front"} mockup with its zones outlined`}
              width={mockup.width}
              height={mockup.height}
              unoptimized
              className="block h-auto w-full"
            />
            {/* SVG attributes rather than inline styles: works under a strict CSP. */}
            <svg
              aria-hidden="true"
              viewBox={`0 0 ${String(mockup.width)} ${String(mockup.height)}`}
              className="absolute inset-0 h-full w-full"
            >
              {drafts
                .filter((draft) => draft.side === side)
                .map((draft) => {
                  const zone = fromDraft(draft);
                  const box = [zone["x"], zone["y"], zone["width"], zone["height"]].map((value) =>
                    typeof value === "number" && Number.isFinite(value) ? value : 0,
                  );
                  const [x = 0, y = 0, width = 0, height = 0] = box;
                  const active = draft.key === selected;
                  return (
                    <g key={draft.key}>
                      <rect
                        x={x * mockup.width}
                        y={y * mockup.height}
                        width={width * mockup.width}
                        height={height * mockup.height}
                        fill={active ? "currentColor" : "none"}
                        fillOpacity={active ? 0.12 : 0}
                        stroke="currentColor"
                        strokeWidth={Math.max(2, mockup.width / 300)}
                        strokeDasharray="12 8"
                        className={active ? "text-accent" : "text-fg-muted"}
                      />
                      <text
                        x={x * mockup.width + 8}
                        y={y * mockup.height + mockup.width / 30}
                        fontSize={mockup.width / 36}
                        fill="currentColor"
                        className={active ? "text-accent" : "text-fg-muted"}
                      >
                        {draft.label}
                      </text>
                    </g>
                  );
                })}
            </svg>
          </div>
          <p className="text-sm text-fg-muted">
            Positions and sizes are percent of the mockup, from its top-left corner. The printed
            width in millimetres drives the customer&apos;s image-resolution warning.
          </p>
        </div>

        <ol className="flex flex-col gap-4">
          {drafts.map((draft, index) => (
            <li key={draft.key}>
              <fieldset
                className={cx(
                  "flex flex-col gap-4 border p-4",
                  draft.key === selected ? "border-accent" : "border-border",
                )}
              >
                <legend className="px-1 label-caps">Zone {index + 1}</legend>
                <div className="grid gap-4 sm:grid-cols-3">
                  <Input
                    label="Id"
                    value={draft.id}
                    maxLength={64}
                    hint="Used by options; fixed once used."
                    onChange={(event) => {
                      change(draft.key, { id: event.target.value });
                    }}
                  />
                  <Input
                    label="Name"
                    value={draft.label}
                    maxLength={60}
                    onChange={(event) => {
                      change(draft.key, { label: event.target.value });
                    }}
                  />
                  <Select
                    label="Side"
                    options={back === null ? SIDES.slice(0, 1) : SIDES}
                    value={draft.side}
                    onChange={(event) => {
                      change(draft.key, { side: sideOf(event.target.value) });
                      setSide(sideOf(event.target.value));
                    }}
                  />
                </div>
                <div className="grid grid-cols-2 gap-4 sm:grid-cols-4">
                  {(
                    [
                      ["x", "Left %"],
                      ["y", "Top %"],
                      ["width", "Width %"],
                      ["height", "Height %"],
                    ] satisfies [keyof ZoneDraft & ("x" | "y" | "width" | "height"), string][]
                  ).map(([field, fieldLabel]) => (
                    <Input
                      key={field}
                      label={fieldLabel}
                      inputMode="decimal"
                      value={draft[field]}
                      onChange={(event) => {
                        change(draft.key, { [field]: event.target.value });
                      }}
                    />
                  ))}
                </div>
                <div className="grid grid-cols-2 gap-4 sm:grid-cols-4">
                  <Input
                    label="Width mm"
                    inputMode="numeric"
                    value={draft.widthMm}
                    onChange={(event) => {
                      change(draft.key, { widthMm: event.target.value });
                    }}
                  />
                  <Input
                    label="Height mm"
                    inputMode="numeric"
                    value={draft.heightMm}
                    onChange={(event) => {
                      change(draft.key, { heightMm: event.target.value });
                    }}
                  />
                  <Checkbox
                    label="Print"
                    checked={draft.print}
                    onChange={(event) => {
                      change(draft.key, { print: event.target.checked });
                    }}
                  />
                  <Checkbox
                    label="Embroidery"
                    checked={draft.embroidery}
                    onChange={(event) => {
                      change(draft.key, { embroidery: event.target.checked });
                    }}
                  />
                </div>
                <div className="flex flex-wrap gap-2">
                  <Button
                    type="button"
                    variant="secondary"
                    aria-pressed={draft.key === selected}
                    onClick={() => {
                      setSelected(draft.key === selected ? null : draft.key);
                      setSide(draft.side);
                    }}
                  >
                    Highlight on mockup
                  </Button>
                  <Button
                    type="button"
                    variant="ghost"
                    onClick={() => {
                      remove(draft.key);
                    }}
                  >
                    Remove zone {index + 1}
                  </Button>
                </div>
              </fieldset>
            </li>
          ))}
          <li>
            <Button type="button" variant="secondary" onClick={add} disabled={drafts.length >= 12}>
              Add a zone
            </Button>
          </li>
        </ol>
      </div>
    </div>
  );
}
