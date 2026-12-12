"use client";

import {
  Button,
  cx,
  formatMoney,
  Input,
  isCurrencyCode,
  isHexColor,
  Select,
  SwatchGroup,
  type SwatchOption,
} from "@repo/ui";
import dynamic from "next/dynamic";
import Image from "next/image";
import Link from "next/link";
import { useRouter } from "next/navigation";
import {
  useCallback,
  useEffect,
  useMemo,
  useRef,
  useState,
  type ChangeEvent,
  type ReactNode,
} from "react";

import {
  DEFAULT_PLACEMENT,
  initialState,
  parseStoredState,
  parseUploaded,
  problemDetail,
  reconcile,
  specFrom,
  stateFromSpec,
  storageKey,
  type Customizer as CustomizerData,
  type DesignState,
  type PlacedImage,
  type PublicOption,
  type Quote,
} from "@/lib/design";

import { addDesignToBag, quoteDesign, refreshPreviews, saveDesign, setShared } from "./actions.ts";
import type { SessionInfo } from "./session.tsx";

const DesignCanvas = dynamic(() => import("@/components/design-canvas"), { ssr: false });

type StepId = "base" | "color" | "material" | "image" | "text" | "review";
const STEP_LABELS: Readonly<Record<StepId, string>> = {
  base: "Base",
  color: "Colour",
  material: "Material",
  image: "Your image",
  text: "Lettering",
  review: "Review",
};
const IMAGE_TYPES: ReadonlySet<string> = new Set(["image/jpeg", "image/png", "image/webp"]);
const QUOTE_DELAY_MS = 350;
const ZOOMS = [1, 1.5, 2];

export interface CustomizerProps {
  readonly data: CustomizerData;
  readonly fonts: Readonly<Record<string, string>>;
  readonly fontClasses: Readonly<Record<string, string>>;
  /** Sign-in page, returning here. */
  readonly loginHref: string;
}

function money(amountMinor: number, currency: string): string {
  return formatMoney({ amountMinor, currency: isCurrencyCode(currency) ? currency : "INR" });
}

const DAY = new Intl.DateTimeFormat("en-IN", {
  weekday: "short",
  day: "numeric",
  month: "short",
  timeZone: "UTC",
});

function day(iso: string): string {
  return DAY.format(new Date(`${iso}T00:00:00Z`));
}

function extra(amountMinor: number, currency: string): string {
  return amountMinor === 0 ? "" : ` (+${money(amountMinor, currency)})`;
}

/** The record without one key (choices that switch between a swatch and a custom colour). */
function without<T>(record: Readonly<Record<string, T>>, key: string): Record<string, T> {
  return Object.fromEntries(Object.entries(record).filter(([name]) => name !== key));
}

/** Every swatch colour on offer: lettering must use one of them (the API checks). */
function paletteOf(data: CustomizerData): SwatchOption[] {
  const palette: SwatchOption[] = [];
  for (const option of data.options) {
    if (option.kind !== "color") continue;
    for (const value of option.values) {
      if (value.hex_color !== null && isHexColor(value.hex_color)) {
        palette.push({
          kind: "color",
          value: value.hex_color,
          label: value.label,
          hex: value.hex_color,
        });
      }
    }
  }
  return palette;
}

function stepsFor(data: CustomizerData): StepId[] {
  const kinds = new Set(data.options.map((option) => option.kind));
  const steps: StepId[] = [];
  if (data.variants.length > 1) steps.push("base");
  if (kinds.has("color")) steps.push("color");
  if (kinds.has("material")) steps.push("material");
  if (kinds.has("image")) steps.push("image");
  if (kinds.has("text") || kinds.has("font")) steps.push("text");
  steps.push("review");
  return steps;
}

function variantLabel(variant: CustomizerData["variants"][number]): string {
  return variant.options.length === 0
    ? variant.sku
    : variant.options.map((option) => option.label).join(" · ");
}

// ---------------------------------------------------------------- choice groups

function ChoiceGroup({
  option,
  value,
  currency,
  onChange,
}: {
  readonly option: PublicOption;
  readonly value: string;
  readonly currency: string;
  readonly onChange: (value: string) => void;
}): ReactNode {
  const swatches: SwatchOption[] = [];
  for (const choice of option.values) {
    const label = `${choice.label}${extra(choice.price_modifier_minor, currency)}`;
    if (choice.swatch_url !== null) {
      swatches.push({ kind: "texture", value: choice.code, label, imageSrc: choice.swatch_url });
    } else if (choice.hex_color !== null && isHexColor(choice.hex_color)) {
      swatches.push({ kind: "color", value: choice.code, label, hex: choice.hex_color });
    }
  }
  if (swatches.length === option.values.length && swatches.length > 0) {
    return (
      <SwatchGroup
        legend={option.label}
        name={option.code}
        options={swatches}
        value={value}
        onValueChange={onChange}
        showLabels
      />
    );
  }
  return (
    <fieldset className="flex flex-col gap-2">
      <legend className="label-caps mb-2">{option.label}</legend>
      {option.values.map((choice) => (
        <label key={choice.code} className="flex min-h-11 items-center gap-3">
          <input
            type="radio"
            name={option.code}
            value={choice.code}
            checked={value === choice.code}
            onChange={() => {
              onChange(choice.code);
            }}
          />
          <span>
            {choice.label}
            <span className="text-fg-muted">{extra(choice.price_modifier_minor, currency)}</span>
          </span>
        </label>
      ))}
    </fieldset>
  );
}

function Notes({
  quote,
  option,
}: {
  readonly quote: Quote | null;
  readonly option: string;
}): ReactNode {
  if (quote === null) return null;
  const issues = quote.issues.filter((note) => note.option === option);
  const warnings = quote.warnings.filter((note) => note.option === option);
  if (issues.length === 0 && warnings.length === 0) return null;
  return (
    <ul className="flex flex-col gap-1 text-sm">
      {issues.map((note) => (
        <li key={note.message} className="text-error">
          {note.message}
        </li>
      ))}
      {warnings.map((note) => (
        <li key={note.message}>{note.message}</li>
      ))}
    </ul>
  );
}

// ---------------------------------------------------------------- image step

function Slider({
  label,
  min,
  max,
  step,
  value,
  onChange,
}: {
  readonly label: string;
  readonly min: number;
  readonly max: number;
  readonly step: number;
  readonly value: number;
  readonly onChange: (value: number) => void;
}): ReactNode {
  return (
    <label className="flex flex-col gap-1">
      <span className="label-caps">{label}</span>
      <input
        type="range"
        min={min}
        max={max}
        step={step}
        value={value}
        className="min-h-11 accent-current"
        onChange={(event) => {
          onChange(Number(event.target.value));
        }}
      />
    </label>
  );
}

function ImageOption({
  option,
  zones,
  image,
  busy,
  quote,
  currency,
  maxMb,
  onUpload,
  onPlace,
  onRemove,
}: {
  readonly option: PublicOption;
  readonly zones: readonly { readonly value: string; readonly label: string }[];
  readonly image: PlacedImage | undefined;
  readonly busy: boolean;
  readonly quote: Quote | null;
  readonly currency: string;
  readonly maxMb: number;
  readonly onUpload: (zone: string, file: File) => void;
  readonly onPlace: (image: PlacedImage) => void;
  readonly onRemove: () => void;
}): ReactNode {
  const [zone, setZone] = useState(image?.zone ?? zones[0]?.value ?? "");
  const placement = image?.placement ?? DEFAULT_PLACEMENT;
  const place = (patch: Partial<PlacedImage["placement"]>): void => {
    if (image !== undefined) onPlace({ ...image, placement: { ...placement, ...patch } });
  };
  return (
    <section className="flex flex-col gap-4 border border-border p-5">
      <h3 className="text-xl">
        {option.label}
        <span className="text-base text-fg-muted">
          {extra(option.price_modifier_minor, currency)}
        </span>
      </h3>
      {option.help_text === null ? null : <p className="text-fg-muted">{option.help_text}</p>}
      {zones.length > 1 ? (
        <Select
          label="Where"
          options={zones}
          value={zone}
          onChange={(event) => {
            setZone(event.target.value);
            if (image !== undefined) onPlace({ ...image, zone: event.target.value });
          }}
        />
      ) : null}
      <label className="flex flex-col gap-2">
        <span className="label-caps">{image === undefined ? "Upload an image" : "Replace"}</span>
        <input
          type="file"
          accept="image/jpeg,image/png,image/webp"
          disabled={busy}
          className="min-h-11 border border-border-strong bg-bg p-2"
          onChange={(event: ChangeEvent<HTMLInputElement>) => {
            const file = event.target.files?.[0];
            if (file !== undefined) onUpload(zone, file);
            event.target.value = "";
          }}
        />
        <span className="text-sm text-fg-muted">
          JPEG, PNG or WebP up to {maxMb} MB. Every file is checked for safety and our atelier
          reviews each design before it is made.
        </span>
      </label>
      {busy ? (
        <p role="status" className="text-sm">
          Uploading and checking your image…
        </p>
      ) : null}
      {image === undefined ? null : (
        <div className="grid gap-4 sm:grid-cols-2">
          <Slider
            label="Size"
            min={0.2}
            max={2}
            step={0.05}
            value={placement.scale}
            onChange={(scale) => {
              place({ scale });
            }}
          />
          <Slider
            label="Rotate"
            min={-180}
            max={180}
            step={1}
            value={placement.rotation}
            onChange={(rotation) => {
              place({ rotation });
            }}
          />
          <Slider
            label="Left – right"
            min={0}
            max={1}
            step={0.01}
            value={placement.x}
            onChange={(x) => {
              place({ x });
            }}
          />
          <Slider
            label="Up – down"
            min={0}
            max={1}
            step={0.01}
            value={placement.y}
            onChange={(y) => {
              place({ y });
            }}
          />
          <div>
            <Button type="button" variant="ghost" onClick={onRemove}>
              Remove image
            </Button>
          </div>
        </div>
      )}
      <Notes quote={quote} option={option.code} />
    </section>
  );
}

// ---------------------------------------------------------------- the customizer

interface Start {
  readonly state: DesignState;
  readonly designId: string | null;
  readonly shareToken: string | null;
}

/** A saved design being reopened wins; else this tab's work in progress; else a fresh start. */
function restore(data: CustomizerData, session: SessionInfo): Start {
  if (session.saved !== null) {
    return {
      state: reconcile(data, stateFromSpec(session.saved.spec, session.saved)),
      designId: session.saved.id,
      shareToken: session.saved.shareToken,
    };
  }
  let stored: DesignState | null = null;
  try {
    stored = parseStoredState(window.sessionStorage.getItem(storageKey(data.product_id)));
  } catch {
    stored = null;
  }
  return {
    state: stored === null ? initialState(data) : reconcile(data, stored),
    designId: null,
    shareToken: null,
  };
}

export default function Editor({
  data,
  fonts,
  fontClasses,
  loginHref,
  session,
}: CustomizerProps & { readonly session: SessionInfo }): ReactNode {
  const csrf = session.csrf;
  const [start] = useState(() => restore(data, session));
  const [state, setState] = useState<DesignState>(start.state);
  const [quote, setQuote] = useState<Quote | null>(null);
  const [quoting, setQuoting] = useState(false);
  const [problem, setProblem] = useState<string | null>(null);
  const [uploading, setUploading] = useState<string | null>(null);
  const [designId, setDesignId] = useState<string | null>(start.designId);
  const [shareToken, setShareToken] = useState<string | null>(start.shareToken);
  const [notice, setNotice] = useState<string | null>(null);
  const [needsSignIn, setNeedsSignIn] = useState(false);
  const [saving, setSaving] = useState(false);
  const [adding, setAdding] = useState(false);
  const router = useRouter();
  const [side, setSide] = useState<"front" | "back">("front");
  const [zoom, setZoom] = useState(1);
  const [canvasReady, setCanvasReady] = useState(false);
  const steps = useMemo(() => stepsFor(data), [data]);
  const [step, setStep] = useState<StepId>(steps[0] ?? "review");
  const sequence = useRef(0);
  const refreshed = useRef(new Set<string>());
  const currency = data.currency;

  useEffect(() => {
    try {
      window.sessionStorage.setItem(storageKey(data.product_id), JSON.stringify(state));
    } catch {
      // Storage full or disabled: the design simply is not kept across a reload.
    }
  }, [data.product_id, state]);

  const spec = useMemo(() => specFrom(data, state), [data, state]);

  // Every change is priced by the API (debounced); stale answers are dropped.
  useEffect(() => {
    sequence.current += 1;
    const mine = sequence.current;
    const timer = window.setTimeout(() => {
      setQuoting(true);
      void quoteDesign(csrf, {
        productId: data.product_id,
        variantId: state.variantId,
        spec,
      }).then((result) => {
        if (mine !== sequence.current) return;
        setQuoting(false);
        if (result.ok) {
          setQuote(result.data);
          setProblem(null);
        } else {
          setProblem(result.message);
        }
      });
    }, QUOTE_DELAY_MS);
    return () => {
      window.clearTimeout(timer);
    };
  }, [csrf, data.product_id, spec, state.variantId]);

  const onImageError = useCallback(
    (uploadId: string) => {
      if (refreshed.current.has(uploadId)) return;
      refreshed.current.add(uploadId);
      void refreshPreviews(csrf).then((result) => {
        if (!result.ok) return;
        const fresh = new Map(result.data.map((item) => [item.uploadId, item.previewUrl]));
        setState((current) => ({
          ...current,
          images: Object.fromEntries(
            Object.entries(current.images).map(([optionCode, image]) => [
              optionCode,
              { ...image, previewUrl: fresh.get(image.uploadId) ?? image.previewUrl },
            ]),
          ),
        }));
      });
    },
    [csrf],
  );
  const onCanvasReady = useCallback(() => {
    setCanvasReady(true);
  }, []);

  function update(patch: (current: DesignState) => DesignState): void {
    setState(patch);
    setNotice(null);
  }

  async function upload(option: PublicOption, zone: string, file: File): Promise<void> {
    if (!IMAGE_TYPES.has(file.type)) {
      setProblem("Upload a JPEG, PNG or WebP image.");
      return;
    }
    if (file.size > data.max_upload_bytes) {
      setProblem(
        `Images must be ${String(Math.round(data.max_upload_bytes / 1048576))} MB or smaller.`,
      );
      return;
    }
    setUploading(option.code);
    setProblem(null);
    try {
      const response = await fetch(
        `/api/customization/uploads?product_id=${encodeURIComponent(data.product_id)}`,
        {
          method: "POST",
          headers: { "Content-Type": file.type, "X-CSRF-Token": csrf },
          body: file,
        },
      );
      const payload: unknown = await response.json();
      const uploaded = response.ok ? parseUploaded(payload) : null;
      if (uploaded === null) {
        setProblem(problemDetail(payload) ?? "That image could not be used.");
        return;
      }
      update((current) => ({
        ...current,
        images: {
          ...current.images,
          [option.code]: {
            zone,
            uploadId: uploaded.id,
            previewUrl: uploaded.previewUrl,
            width: uploaded.width,
            height: uploaded.height,
            placement: DEFAULT_PLACEMENT,
          },
        },
      }));
    } catch {
      setProblem("We couldn't upload that image just now. Please try again.");
    } finally {
      setUploading(null);
    }
  }

  async function save(): Promise<void> {
    setSaving(true);
    const result = await saveDesign(csrf, designId, state.name, {
      productId: data.product_id,
      variantId: state.variantId,
      spec,
    });
    setSaving(false);
    if (!result.ok) {
      setProblem(result.message);
      setNeedsSignIn(result.signIn === true);
      return;
    }
    setDesignId(result.data.id);
    setShareToken(result.data.shareToken);
    setQuote(result.data.quote);
    setProblem(null);
    setNotice("Saved to your account. Our atelier will review your design before it is made.");
    const url = new URL(window.location.href);
    url.searchParams.set("design", result.data.id);
    window.history.replaceState(null, "", url);
  }

  async function addToBag(): Promise<void> {
    setAdding(true);
    const result = await addDesignToBag(csrf, designId, state.name, {
      productId: data.product_id,
      variantId: state.variantId,
      spec,
    });
    setAdding(false);
    if (!result.ok) {
      setProblem(result.message);
      return;
    }
    setDesignId(result.data);
    setProblem(null);
    router.push("/bag");
  }

  async function share(on: boolean): Promise<void> {
    if (designId === null) return;
    const result = await setShared(csrf, designId, on);
    if (!result.ok) {
      setProblem(result.message);
      return;
    }
    setShareToken(result.data);
    setNotice(on ? "Share link ready." : "Share link turned off.");
  }

  const shareUrl =
    shareToken === null || typeof window === "undefined"
      ? null
      : `${window.location.origin}/designs/${shareToken}`;
  const index = steps.indexOf(step);
  const zoneChoices = (ids: readonly string[]) =>
    data.zones
      .filter((zone) => ids.includes(zone.id))
      .map((zone) => ({ value: zone.id, label: zone.label }));
  const palette = paletteOf(data);

  return (
    <div className="grid gap-10 lg:grid-cols-[minmax(0,11fr)_minmax(0,9fr)] lg:gap-16">
      <div className="flex flex-col gap-3 lg:sticky lg:top-8 lg:self-start">
        <div className="flex flex-wrap items-center gap-2">
          {data.back === null ? null : (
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
          <div role="group" aria-label="Zoom" className="ml-auto flex gap-2">
            <Button
              type="button"
              variant="secondary"
              disabled={zoom === ZOOMS[0]}
              onClick={() => {
                setZoom(ZOOMS[Math.max(0, ZOOMS.indexOf(zoom) - 1)] ?? 1);
              }}
            >
              <span aria-hidden="true">−</span>
              <span className="sr-only">Zoom out</span>
            </Button>
            <Button
              type="button"
              variant="secondary"
              disabled={zoom === ZOOMS[ZOOMS.length - 1]}
              onClick={() => {
                setZoom(ZOOMS[Math.min(ZOOMS.length - 1, ZOOMS.indexOf(zoom) + 1)] ?? 1);
              }}
            >
              <span aria-hidden="true">+</span>
              <span className="sr-only">Zoom in</span>
            </Button>
          </div>
        </div>
        {/* Poster and canvas share one grid cell: the canvas takes over without moving anything. */}
        <div className="grid overflow-auto border border-border bg-surface">
          <Image
            src={data.front.url}
            alt={canvasReady ? "" : `${data.name}, ready to personalise`}
            width={data.front.width}
            height={data.front.height}
            preload
            sizes="(min-width: 1024px) 55vw, 100vw"
            className={cx(
              "col-start-1 row-start-1 h-auto w-full",
              canvasReady ? "hidden" : "block",
            )}
          />
          <div className="col-start-1 row-start-1">
            <DesignCanvas
              customizer={data}
              state={state}
              side={side}
              fonts={fonts}
              zoom={zoom}
              showZones={step !== "review"}
              onImageError={onImageError}
              onReady={onCanvasReady}
            />
          </div>
        </div>
        <p className="text-sm text-fg-muted">
          Preview for guidance: colours and placement are refined by hand in our atelier.
        </p>
      </div>

      <div className="flex flex-col gap-8">
        <nav aria-label="Customisation steps">
          <ol className="flex flex-wrap gap-x-4 gap-y-2">
            {steps.map((id, position) => (
              <li key={id}>
                <button
                  type="button"
                  aria-current={id === step ? "step" : undefined}
                  className={cx(
                    "min-h-11 border-b-2 px-1",
                    id === step ? "border-current" : "border-transparent text-fg-muted",
                  )}
                  onClick={() => {
                    setStep(id);
                  }}
                >
                  {position + 1}. {STEP_LABELS[id]}
                </button>
              </li>
            ))}
          </ol>
        </nav>

        <section aria-labelledby="step-heading" className="flex flex-col gap-6">
          <h2 id="step-heading" className="text-3xl">
            {STEP_LABELS[step]}
          </h2>

          {step === "base" ? (
            <Select
              label="Choose your base"
              options={data.variants.map((variant) => ({
                value: variant.id,
                label: `${variantLabel(variant)} — ${money(variant.price_minor, currency)}`,
              }))}
              value={state.variantId ?? ""}
              onChange={(event) => {
                const variantId = event.target.value;
                update((current) => ({ ...current, variantId }));
              }}
            />
          ) : null}

          {step === "color"
            ? data.options
                .filter((option) => option.kind === "color")
                .map((option) => (
                  <div key={option.code} className="flex flex-col gap-3">
                    <ChoiceGroup
                      option={option}
                      value={state.choices[option.code] ?? ""}
                      currency={currency}
                      onChange={(value) => {
                        update((current) => ({
                          ...current,
                          customHex: without(current.customHex, option.code),
                          choices: { ...current.choices, [option.code]: value },
                        }));
                      }}
                    />
                    {data.allow_custom_hex ? (
                      <label className="flex min-h-11 items-center gap-3">
                        <input
                          type="color"
                          value={state.customHex[option.code] ?? "#c9a227"}
                          className="size-11 border border-border"
                          onChange={(event) => {
                            const hex = event.target.value;
                            update((current) => ({
                              ...current,
                              choices: without(current.choices, option.code),
                              customHex: { ...current.customHex, [option.code]: hex },
                            }));
                          }}
                        />
                        <span>Or choose any colour</span>
                      </label>
                    ) : null}
                    <Notes quote={quote} option={option.code} />
                  </div>
                ))
            : null}

          {step === "material"
            ? data.options
                .filter((option) => option.kind === "material")
                .map((option) => (
                  <div key={option.code} className="flex flex-col gap-3">
                    <ChoiceGroup
                      option={option}
                      value={state.choices[option.code] ?? ""}
                      currency={currency}
                      onChange={(value) => {
                        update((current) => ({
                          ...current,
                          choices: { ...current.choices, [option.code]: value },
                        }));
                      }}
                    />
                    <Notes quote={quote} option={option.code} />
                  </div>
                ))
            : null}

          {step === "image"
            ? data.options
                .filter((option) => option.kind === "image")
                .map((option) => (
                  <ImageOption
                    key={option.code}
                    option={option}
                    zones={zoneChoices(option.rules.image?.zone_ids ?? [])}
                    image={state.images[option.code]}
                    busy={uploading === option.code}
                    quote={quote}
                    currency={currency}
                    maxMb={Math.round(data.max_upload_bytes / 1048576)}
                    onUpload={(zone, file) => {
                      void upload(option, zone, file);
                    }}
                    onPlace={(image) => {
                      update((current) => ({
                        ...current,
                        images: { ...current.images, [option.code]: image },
                      }));
                    }}
                    onRemove={() => {
                      update((current) => ({
                        ...current,
                        images: without(current.images, option.code),
                      }));
                    }}
                  />
                ))
            : null}

          {step === "text"
            ? data.options
                .filter((option) => option.kind === "text" || option.kind === "font")
                .map((option) => {
                  if (option.kind === "font") {
                    return (
                      <fieldset key={option.code} className="flex flex-col gap-2">
                        <legend className="label-caps mb-2">{option.label}</legend>
                        {option.values.map((choice) => (
                          <label key={choice.code} className="flex min-h-11 items-center gap-3">
                            <input
                              type="radio"
                              name={option.code}
                              value={choice.code}
                              checked={state.choices[option.code] === choice.code}
                              onChange={() => {
                                update((current) => ({
                                  ...current,
                                  choices: { ...current.choices, [option.code]: choice.code },
                                }));
                              }}
                            />
                            <span
                              className={cx(
                                "text-2xl",
                                fontClasses[choice.font_family ?? ""] ?? "",
                              )}
                            >
                              {choice.label}
                            </span>
                            <span className="text-fg-muted">
                              {extra(choice.price_modifier_minor, currency)}
                            </span>
                          </label>
                        ))}
                      </fieldset>
                    );
                  }
                  const rules = option.rules.text;
                  const entry = state.texts[option.code];
                  const zones = zoneChoices(rules?.zone_ids ?? []);
                  const zone = entry?.zone ?? zones[0]?.value ?? "";
                  const write = (patch: Partial<NonNullable<typeof entry>>): void => {
                    update((current) => ({
                      ...current,
                      texts: {
                        ...current.texts,
                        [option.code]: {
                          zone,
                          text: "",
                          colorHex: null,
                          ...current.texts[option.code],
                          ...patch,
                        },
                      },
                    }));
                  };
                  return (
                    <section
                      key={option.code}
                      className="flex flex-col gap-4 border border-border p-5"
                    >
                      <h3 className="text-xl">
                        {option.label}
                        <span className="text-base text-fg-muted">
                          {extra(option.price_modifier_minor, currency)}
                        </span>
                      </h3>
                      {zones.length > 1 ? (
                        <Select
                          label="Where"
                          options={zones}
                          value={zone}
                          onChange={(event) => {
                            write({ zone: event.target.value });
                          }}
                        />
                      ) : null}
                      <Input
                        label={option.label}
                        value={entry?.text ?? ""}
                        maxLength={rules?.max_length ?? 60}
                        autoComplete="off"
                        spellCheck={false}
                        hint={
                          rules?.charset === "monogram"
                            ? `Up to ${String(rules.max_length)} letters; full stops allowed.`
                            : `Up to ${String(rules?.max_length ?? 60)} characters: letters, digits, spaces and . , ' & - ! ?`
                        }
                        onChange={(event) => {
                          write({ text: event.target.value });
                        }}
                      />
                      {palette.length === 0 ? null : (
                        <SwatchGroup
                          legend="Lettering colour"
                          name={`${option.code}-colour`}
                          options={palette}
                          value={entry?.colorHex ?? ""}
                          onValueChange={(colorHex) => {
                            write({ colorHex });
                          }}
                        />
                      )}
                      <Notes quote={quote} option={option.code} />
                    </section>
                  );
                })
            : null}

          {step === "review" ? (
            <div className="flex flex-col gap-6">
              {quote === null ? (
                <p className="text-fg-muted">Working out your price…</p>
              ) : (
                <dl className="grid grid-cols-[1fr_auto] gap-x-6 gap-y-2">
                  <dt>{data.name}</dt>
                  <dd className="text-right tabular-nums">{money(quote.base_minor, currency)}</dd>
                  {quote.lines.map((line) => (
                    <div key={line.label} className="contents">
                      <dt className="text-fg-muted">{line.label}</dt>
                      <dd className="text-right tabular-nums">
                        {line.amount_minor === 0 ? "Included" : money(line.amount_minor, currency)}
                      </dd>
                    </div>
                  ))}
                </dl>
              )}
              {quote !== null && quote.issues.length > 0 ? (
                <div role="alert" className="border border-error p-4">
                  <p className="mb-2">Before saving:</p>
                  <ul className="list-disc pl-5">
                    {quote.issues.map((note) => (
                      <li key={`${note.option ?? ""}:${note.message}`}>{note.message}</li>
                    ))}
                  </ul>
                </div>
              ) : null}
              {quote !== null && quote.warnings.length > 0 ? (
                <ul className="list-disc pl-5 text-sm">
                  {quote.warnings.map((note) => (
                    <li key={`${note.option ?? ""}:${note.message}`}>{note.message}</li>
                  ))}
                </ul>
              ) : null}
              <p className="border-l-2 border-current pl-4">
                Our atelier will review your design before it is made, and will contact you if
                anything needs adjusting.
              </p>
              <Input
                label="Name this design (optional)"
                value={state.name}
                maxLength={120}
                onChange={(event) => {
                  const name = event.target.value;
                  update((current) => ({ ...current, name }));
                }}
              />
              <div className="flex flex-wrap gap-3">
                <Button
                  type="button"
                  size="lg"
                  loading={adding}
                  disabled={quote?.valid !== true}
                  onClick={() => {
                    void addToBag();
                  }}
                >
                  Add to bag
                </Button>
                <Button
                  type="button"
                  variant="secondary"
                  size="lg"
                  loading={saving}
                  disabled={quote?.valid !== true}
                  onClick={() => {
                    void save();
                  }}
                >
                  {designId === null ? "Save to my account" : "Save changes"}
                </Button>
                {designId === null ? null : shareToken === null ? (
                  <Button
                    type="button"
                    variant="secondary"
                    onClick={() => {
                      void share(true);
                    }}
                  >
                    Create a share link
                  </Button>
                ) : (
                  <Button
                    type="button"
                    variant="ghost"
                    onClick={() => {
                      void share(false);
                    }}
                  >
                    Turn off share link
                  </Button>
                )}
              </div>
              {needsSignIn ? (
                <p>
                  <Link href={{ pathname: "/account/login", query: { next: loginHref } }}>
                    Sign in or create an account
                  </Link>{" "}
                  to save. Your design stays here while you do.
                </p>
              ) : null}
              {shareUrl === null ? null : (
                <div className="flex flex-col gap-2">
                  <Input label="Share link" value={shareUrl} readOnly />
                  <div>
                    <Button
                      type="button"
                      variant="secondary"
                      onClick={() => {
                        void navigator.clipboard.writeText(shareUrl).then(() => {
                          setNotice("Link copied.");
                        });
                      }}
                    >
                      Copy link
                    </Button>
                  </div>
                </div>
              )}
            </div>
          ) : null}

          <div className="flex gap-3">
            {index > 0 ? (
              <Button
                type="button"
                variant="secondary"
                onClick={() => {
                  setStep(steps[index - 1] ?? step);
                }}
              >
                Back
              </Button>
            ) : null}
            {index < steps.length - 1 ? (
              <Button
                type="button"
                onClick={() => {
                  setStep(steps[index + 1] ?? step);
                }}
              >
                Next: {STEP_LABELS[steps[index + 1] ?? "review"]}
              </Button>
            ) : null}
          </div>
        </section>

        <aside
          aria-label="Price and delivery"
          className="flex flex-col gap-2 border-t border-border pt-6"
        >
          <p aria-live="polite" className="flex items-baseline justify-between gap-4">
            <span className="label-caps">Total</span>
            <span className="text-2xl tabular-nums">
              {quote === null ? "—" : money(quote.total_minor, currency)}
              {quoting ? <span className="sr-only"> (updating)</span> : null}
            </span>
          </p>
          {quote === null ? null : (
            <p className="text-sm text-fg-muted">
              Made in about {quote.production_days} days · ships by {day(quote.ships_by)} · arrives{" "}
              {day(quote.delivery_from)} – {day(quote.delivery_to)}
            </p>
          )}
          <p className="text-sm text-fg-muted">Inclusive of all taxes.</p>
          {problem === null ? null : (
            <p role="alert" className="text-error">
              {problem}
            </p>
          )}
          {notice === null ? null : (
            <p role="status" className="text-success">
              {notice}
            </p>
          )}
        </aside>
      </div>
    </div>
  );
}
