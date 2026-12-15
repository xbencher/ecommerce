"use client";

import type { UrlObject } from "node:url";

import Image from "next/image";
import Link from "next/link";
import { useState, type CSSProperties, type ReactNode } from "react";

export interface CollagePiece {
  readonly id: string;
  readonly name: string;
  readonly price: string;
  readonly href: UrlObject;
  readonly image: { readonly url: string; readonly width: number; readonly height: number };
}

/** How each card leans in the stack (degrees) and how far it sits off centre (% of the card). */
const STACK = [
  { rotate: -9, x: -6, y: 3 },
  { rotate: 7, x: 7, y: -2 },
  { rotate: -3, x: -2, y: -6 },
  { rotate: 12, x: 9, y: 5 },
  { rotate: -14, x: -9, y: -3 },
  { rotate: 3, x: 1, y: 2 },
] as const;

/** Cards are 42% of the square's width with a 4:5 shape, so 52.5% of its height. */
const CARD_W = 0.42;
const CARD_H = 0.525;

function stacked(index: number): string {
  const lean = STACK[index % STACK.length] ?? STACK[0];
  return `translate(${String(lean.x)}%, ${String(lean.y)}%) rotate(${String(lean.rotate)}deg)`;
}

/** Two rows of cells across the square; each card zooms out to the centre of its cell. */
function scattered(index: number, count: number): string {
  const cols = Math.ceil(count / 2);
  const col = index % cols;
  const row = Math.floor(index / cols);
  const scale = Math.min(0.72, 0.9 / (CARD_W * cols));
  const cellX = (col + 0.5) / cols - 0.5;
  const cellY = (row + 0.5) / 2 - 0.5;
  const tilt = index % 2 === 0 ? -3 : 3;
  // translate() percentages are of the card itself, so convert from the square's.
  const x = (cellX / CARD_W) * 100;
  const y = (cellY / CARD_H) * 100;
  return `translate(${x.toFixed(1)}%, ${y.toFixed(1)}%) rotate(${String(tilt)}deg) scale(${scale.toFixed(3)})`;
}

/**
 * An overlapping pile of product photos. Clicking it scatters the pieces out into a grid,
 * each one a link to its page; "Stack them back" gathers them again. While stacked the
 * links are inert, so keyboard and screen-reader users meet the one button first.
 */
export function ProductCollage({
  pieces,
}: {
  readonly pieces: readonly CollagePiece[];
}): ReactNode {
  const [open, setOpen] = useState(false);
  const shown = pieces.slice(0, STACK.length);
  return (
    <div className="flex flex-col items-center gap-4">
      <div className={`relative aspect-square w-full max-w-xl ${open ? "" : "ui-collage-idle"}`}>
        <ul
          id="hero-collage"
          aria-label="Featured pieces"
          inert={!open}
          className="absolute inset-0"
        >
          {shown.map((piece, index) => {
            const style: CSSProperties = {
              transform: open ? scattered(index, shown.length) : stacked(index),
              transitionDelay: `${String((open ? index : shown.length - 1 - index) * 45)}ms`,
              zIndex: open ? 1 : index + 1,
            };
            return (
              <li
                key={piece.id}
                style={style}
                className="absolute top-[23.75%] left-[29%] aspect-[4/5] w-[42%] motion-safe:transition-transform motion-safe:duration-[900ms] motion-safe:ease-[cubic-bezier(0.34,1.4,0.64,1)]"
              >
                <Link
                  href={piece.href}
                  className="group/piece relative block h-full overflow-hidden rounded-2xl bg-surface-raised text-fg no-underline shadow-2xl shadow-black/60 ring-1 ring-white/10 light:shadow-black/20 light:ring-black/5"
                >
                  <Image
                    src={piece.image.url}
                    alt=""
                    width={piece.image.width}
                    height={piece.image.height}
                    sizes="(min-width: 1024px) 260px, 45vw"
                    preload={index >= shown.length - 2}
                    className="h-full w-full object-cover motion-safe:transition-[scale] motion-safe:duration-slow motion-safe:ease-standard motion-safe:group-hover/piece:scale-105"
                  />
                  <span
                    className={`absolute inset-x-2 bottom-2 flex flex-col rounded-xl bg-surface/85 px-3 py-2 text-xs backdrop-blur transition-opacity duration-base ${open ? "opacity-100 delay-500" : "opacity-0"}`}
                  >
                    <span className="truncate font-medium">{piece.name}</span>
                    <span className="text-fg-muted">{piece.price}</span>
                  </span>
                </Link>
              </li>
            );
          })}
        </ul>
        {open ? null : (
          <button
            type="button"
            aria-controls="hero-collage"
            aria-expanded={false}
            onClick={() => {
              setOpen(true);
            }}
            className="group/stack absolute inset-[15%] z-20 flex cursor-pointer items-end justify-center rounded-3xl bg-transparent pb-2"
          >
            <span className="translate-y-6 rounded-full bg-primary px-5 py-2.5 text-sm font-medium text-on-primary shadow-lg shadow-black/50 light:shadow-black/20 transition-transform duration-base ease-standard group-hover/stack:scale-105">
              Tap to explore the pieces
            </span>
          </button>
        )}
      </div>
      {/* Always the same height, so the hero never shifts when the button appears. */}
      <div className="flex min-h-11 items-center">
        {open ? (
          <button
            type="button"
            aria-controls="hero-collage"
            aria-expanded
            onClick={() => {
              setOpen(false);
            }}
            className="label-caps inline-flex min-h-11 cursor-pointer items-center gap-2 rounded-full border border-border-subtle bg-transparent px-5 text-fg transition-colors duration-fast hover:border-border-strong"
          >
            <span aria-hidden="true">↺</span> Stack them back
          </button>
        ) : null}
      </div>
    </div>
  );
}
