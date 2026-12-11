"use client";

import { cx } from "@repo/ui";
import { useEffect, useRef, type ReactNode } from "react";

import {
  describeDesign,
  fitFontSize,
  placedRect,
  zoneRect,
  type Customizer,
  type DesignState,
  type PublicOption,
} from "@/lib/design";

/**
 * The live preview, drawn with the native Canvas 2D API (no library: ADR 0013). Loaded with
 * next/dynamic, so this code ships only when the customizer mounts. Everything drawn here is
 * an approximation for the shopper; the atelier works from the saved spec and the print files.
 */

export interface DesignCanvasProps {
  readonly customizer: Customizer;
  readonly state: DesignState;
  readonly side: "front" | "back";
  readonly fonts: Readonly<Record<string, string>>;
  /** 1, 1.5 or 2. */
  readonly zoom: number;
  /** Outline the print/embroidery zones (while designing, not on a shared view). */
  readonly showZones: boolean;
  /** An image failed to load (e.g. its signed link expired). */
  readonly onImageError?: (uploadId: string) => void;
  readonly onReady?: () => void;
}

const INK = "#1f1a17";
const ZOOM_CLASSES: Readonly<Record<string, string>> = {
  "1": "w-full",
  "1.5": "w-[150%]",
  "2": "w-[200%]",
};

function loadImage(cache: Map<string, Promise<HTMLImageElement>>, url: string) {
  let pending = cache.get(url);
  if (pending === undefined) {
    const image = new Image();
    image.decoding = "async";
    image.src = url;
    pending = image.decode().then(() => image);
    // A failed load is not cached: a refreshed (re-signed) URL is a new key anyway.
    pending.catch(() => cache.delete(url));
    cache.set(url, pending);
  }
  return pending;
}

function chosenHex(customizer: Customizer, state: DesignState, appliesTo: string): string | null {
  for (const option of customizer.options) {
    if (option.kind !== "color" || option.rules.color?.applies_to !== appliesTo) continue;
    const custom = state.customHex[option.code];
    if (custom !== undefined) return custom;
    const value = option.values.find((v) => v.code === state.choices[option.code]);
    if (value?.hex_color !== null && value?.hex_color !== undefined) return value.hex_color;
  }
  return null;
}

function chosenValue(option: PublicOption, state: DesignState) {
  return option.values.find((v) => v.code === state.choices[option.code]);
}

/** Multiplies a colour or a texture over the product, keeping the mockup's own shading. */
function shade(
  layers: Map<string, HTMLCanvasElement>,
  key: string,
  base: HTMLImageElement,
  fill: string | CanvasPattern,
  width: number,
  height: number,
): HTMLCanvasElement {
  // Cached per mockup, fill and size: typing a monogram does not re-tint the whole product.
  const cacheKey = `${base.src}|${key}|${String(width)}x${String(height)}`;
  const cached = layers.get(cacheKey);
  if (cached !== undefined) return cached;
  if (layers.size > 24) layers.clear();
  const layer = document.createElement("canvas");
  layers.set(cacheKey, layer);
  layer.width = width;
  layer.height = height;
  const ctx = layer.getContext("2d");
  if (ctx === null) return layer;
  ctx.drawImage(base, 0, 0, width, height);
  ctx.globalCompositeOperation = "multiply";
  ctx.fillStyle = fill;
  ctx.fillRect(0, 0, width, height);
  // Only where the product is: transparent surroundings stay transparent.
  ctx.globalCompositeOperation = "destination-in";
  ctx.drawImage(base, 0, 0, width, height);
  return layer;
}

interface Drawing extends Pick<
  DesignCanvasProps,
  "customizer" | "state" | "side" | "fonts" | "showZones" | "zoom"
> {
  readonly onImageError: ((uploadId: string) => void) | undefined;
}

interface Caches {
  readonly images: Map<string, Promise<HTMLImageElement>>;
  readonly layers: Map<string, HTMLCanvasElement>;
}

/** Pixels actually shown (CSS width × zoom × device pixel ratio), never above the mockup's. */
function drawingSize(canvas: HTMLCanvasElement, customizer: Customizer, zoom: number) {
  const shown = (canvas.parentElement?.clientWidth ?? customizer.front.width) * zoom;
  const ratio = Math.min(1, (shown * (window.devicePixelRatio || 1)) / customizer.front.width);
  return {
    width: Math.max(1, Math.round(customizer.front.width * ratio)),
    height: Math.max(1, Math.round(customizer.front.height * ratio)),
  };
}

async function draw(canvas: HTMLCanvasElement, drawing: Drawing, caches: Caches): Promise<void> {
  const { customizer, state, side, fonts, showZones, zoom, onImageError } = drawing;
  const cache = caches.images;
  const mockup = side === "back" && customizer.back !== null ? customizer.back : customizer.front;
  const { width, height } = drawingSize(canvas, customizer, zoom);
  const ctx = canvas.getContext("2d");
  if (ctx === null) return;

  const base = await loadImage(cache, mockup.url);
  const pictures = new Map<string, HTMLImageElement>();
  await Promise.all(
    Object.values(state.images).map(async (image) => {
      try {
        pictures.set(image.uploadId, await loadImage(cache, image.previewUrl));
      } catch {
        onImageError?.(image.uploadId);
      }
    }),
  );
  let texture: HTMLImageElement | null = null;
  for (const option of customizer.options) {
    const swatch = option.kind === "material" ? chosenValue(option, state)?.swatch_url : null;
    if (swatch !== null && swatch !== undefined) {
      texture = await loadImage(cache, swatch).catch(() => null);
    }
  }
  const fontOption = customizer.options.find((option) => option.kind === "font");
  const family = fontOption === undefined ? undefined : chosenValue(fontOption, state)?.font_family;
  const stack = fonts[family ?? "Cormorant Garamond"] ?? "serif";
  await document.fonts.load(`64px ${stack}`).catch(() => undefined);

  if (canvas.width !== width) canvas.width = width;
  if (canvas.height !== height) canvas.height = height;
  ctx.clearRect(0, 0, width, height);

  const baseHex = chosenHex(customizer, state, "base");
  const tinted =
    baseHex === null ? base : shade(caches.layers, baseHex, base, baseHex, width, height);
  ctx.drawImage(tinted, 0, 0, width, height);
  const pattern = texture === null ? null : ctx.createPattern(texture, "repeat");
  if (texture !== null && pattern !== null) {
    // The material's texture over the colour, at partial strength so the colour still reads.
    ctx.globalAlpha = 0.45;
    ctx.drawImage(
      shade(caches.layers, texture.src, base, pattern, width, height),
      0,
      0,
      width,
      height,
    );
    ctx.globalAlpha = 1;
  }

  const zones = customizer.zones.filter((zone) => zone.side === side);
  const byId = new Map(zones.map((zone) => [zone.id, zone]));
  for (const image of Object.values(state.images)) {
    const zone = byId.get(image.zone);
    const picture = pictures.get(image.uploadId);
    if (zone === undefined || picture === undefined) continue;
    const box = zoneRect(zone, width, height);
    const at = placedRect(box, picture.naturalWidth, picture.naturalHeight, image.placement);
    ctx.save();
    ctx.beginPath();
    ctx.rect(box.x, box.y, box.width, box.height);
    ctx.clip();
    ctx.translate(at.x + at.width / 2, at.y + at.height / 2);
    ctx.rotate((image.placement.rotation * Math.PI) / 180);
    ctx.drawImage(picture, -at.width / 2, -at.height / 2, at.width, at.height);
    ctx.restore();
  }

  const ink = chosenHex(customizer, state, "thread") ?? INK;
  for (const [optionCode, entry] of Object.entries(state.texts)) {
    const zone = byId.get(entry.zone);
    const option = customizer.options.find((o) => o.code === optionCode);
    const content = entry.text.trim();
    if (zone === undefined || option === undefined || content === "") continue;
    const lines = (option.rules.text?.uppercase === true ? content.toUpperCase() : content).split(
      "\n",
    );
    const box = zoneRect(zone, width, height);
    const size = fitFontSize(lines, box, (line, px) => {
      ctx.font = `${String(px)}px ${stack}`;
      return ctx.measureText(line).width;
    });
    ctx.font = `${String(size)}px ${stack}`;
    ctx.fillStyle = entry.colorHex ?? ink;
    ctx.textAlign = "center";
    ctx.textBaseline = "middle";
    const top = box.y + box.height / 2 - ((lines.length - 1) * size * 1.1) / 2;
    lines.forEach((line, index) => {
      ctx.fillText(line, box.x + box.width / 2, top + index * size * 1.1);
    });
  }

  if (showZones) {
    ctx.save();
    ctx.setLineDash([12, 8]);
    ctx.lineWidth = Math.max(2, width / 400);
    ctx.strokeStyle = "rgba(31, 26, 23, 0.55)";
    for (const zone of zones) {
      const box = zoneRect(zone, width, height);
      ctx.strokeRect(box.x, box.y, box.width, box.height);
    }
    ctx.restore();
  }
}

export default function DesignCanvas(props: DesignCanvasProps): ReactNode {
  const canvasRef = useRef<HTMLCanvasElement>(null);
  const caches = useRef<Caches>({ images: new Map(), layers: new Map() });
  const first = useRef(true);
  const { customizer, state, side, fonts, zoom, showZones, onImageError, onReady } = props;

  // Redrawn only when what it shows changes. The first draw waits for an idle moment so it
  // never lengthens the page's hydration; later ones run on the next frame.
  useEffect(() => {
    const canvas = canvasRef.current;
    if (canvas === null) return;
    let current = true;
    const run = (): void => {
      const drawing = { customizer, state, side, fonts, showZones, zoom, onImageError };
      void draw(canvas, drawing, caches.current)
        .then(() => {
          if (current) onReady?.();
        })
        .catch(() => undefined);
    };
    let cancel: () => void;
    if (first.current && "requestIdleCallback" in window) {
      const handle = window.requestIdleCallback(run, { timeout: 1500 });
      cancel = () => {
        window.cancelIdleCallback(handle);
      };
    } else {
      const handle = window.requestAnimationFrame(run);
      cancel = () => {
        window.cancelAnimationFrame(handle);
      };
    }
    first.current = false;
    return () => {
      current = false;
      cancel();
    };
  }, [customizer, state, side, fonts, showZones, zoom, onImageError, onReady]);

  return (
    <figure className="m-0">
      <canvas
        ref={canvasRef}
        aria-hidden="true"
        width={customizer.front.width}
        height={customizer.front.height}
        className={cx("block h-auto max-w-none", ZOOM_CLASSES[String(zoom)] ?? "w-full")}
      />
      <figcaption className="sr-only">{describeDesign(customizer, state, side)}</figcaption>
    </figure>
  );
}
