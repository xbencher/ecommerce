import Link from "next/link";
import type { ComponentProps, ReactNode } from "react";

/**
 * Building blocks of the storefront look (ADR 0022). All server-rendered: no JavaScript.
 */

/** The round, dashed call to action ("Shop the drop"), also for plain in-page anchors. */
export const CIRCLE_LINK =
  "inline-flex size-32 shrink-0 items-center justify-center rounded-full border-2 border-dashed border-link p-4 text-center text-base leading-tight text-link no-underline motion-safe:transition-colors motion-safe:duration-base hover:border-solid hover:border-accent hover:bg-accent hover:text-on-accent";

export function CircleLink({
  href,
  children,
  className = "",
}: {
  readonly href: ComponentProps<typeof Link>["href"];
  readonly children: ReactNode;
  readonly className?: string;
}): ReactNode {
  return (
    <Link href={href} className={`${CIRCLE_LINK} ${className}`}>
      {children}
    </Link>
  );
}

/**
 * The tilted orange strip with words running across it. Screen readers hear the words once;
 * the repeats that make the loop seamless are hidden from them.
 */
export function Strip({
  words,
  tilt = "-rotate-2",
}: {
  readonly words: readonly string[];
  readonly tilt?: string;
}): ReactNode {
  const run = (hidden: boolean): ReactNode => (
    <span aria-hidden={hidden ? true : undefined} className="flex shrink-0 items-center">
      {[...words, ...words].map((word, index) => (
        <span key={index} className="flex items-center">
          <span className="px-6">{word}</span>
          <span aria-hidden="true" className="text-4xl sm:text-5xl">
            ✱
          </span>
        </span>
      ))}
    </span>
  );
  return (
    <div className="relative z-10 mx-[calc(50%-50vw)] overflow-hidden py-8">
      <div className={`-mx-8 overflow-hidden bg-accent py-4 text-on-accent ${tilt}`}>
        <p className="flex w-max font-display text-4xl uppercase sm:text-6xl motion-safe:animate-strip">
          <span className="sr-only">{words.join(". ")}</span>
          {run(true)}
          {run(true)}
        </p>
      </div>
    </div>
  );
}

export type Silhouette = "scarf" | "muffler" | "bag";

/** Which outline suits a category, from its address: anything unknown gets the scarf. */
export function silhouetteFor(path: string): Silhouette {
  if (path.includes("muffler")) return "muffler";
  if (path.includes("bag")) return "bag";
  return "scarf";
}

interface Art {
  readonly ground: string;
  readonly shape: string;
  readonly line: string;
}

const FIRST_ART: Art = { ground: "fill-accent", shape: "fill-surface", line: "stroke-fg" };
const ARTS: readonly Art[] = [
  FIRST_ART,
  { ground: "fill-fg", shape: "fill-accent", line: "stroke-surface" },
  { ground: "fill-surface-raised", shape: "fill-fg", line: "stroke-accent" },
];

/**
 * Artwork shown wherever a photo goes until one is uploaded in the admin: a bold block of
 * colour with the product's outline. Decorative only.
 */
export function PlaceholderArt({
  silhouette,
  tone = 0,
  className = "",
}: {
  readonly silhouette: Silhouette;
  readonly tone?: number;
  readonly className?: string;
}): ReactNode {
  const art = ARTS[Math.abs(tone) % ARTS.length] ?? FIRST_ART;
  return (
    <svg
      aria-hidden="true"
      focusable="false"
      viewBox="0 0 400 500"
      preserveAspectRatio="xMidYMid slice"
      className={`block ${className}`}
    >
      <rect width="400" height="500" className={art.ground} />
      {silhouette === "scarf" ? (
        <g transform="rotate(-12 200 250)">
          <rect x="85" y="135" width="230" height="230" rx="10" className={art.shape} />
          <rect
            x="105"
            y="155"
            width="190"
            height="190"
            rx="6"
            fill="none"
            strokeWidth="4"
            strokeDasharray="10 8"
            className={art.line}
          />
        </g>
      ) : null}
      {silhouette === "muffler" ? (
        <g transform="rotate(8 200 250)">
          <rect x="150" y="60" width="100" height="330" rx="8" className={art.shape} />
          {[160, 180, 200, 220, 240].map((x) => (
            <line key={x} x1={x} y1="390" x2={x} y2="440" strokeWidth="6" className={art.line} />
          ))}
          <line x1="150" y1="140" x2="250" y2="140" strokeWidth="4" className={art.line} />
          <line x1="150" y1="310" x2="250" y2="310" strokeWidth="4" className={art.line} />
        </g>
      ) : null}
      {silhouette === "bag" ? (
        <g>
          <path
            d="M140 200 C140 110 260 110 260 200"
            fill="none"
            strokeWidth="16"
            className={art.line}
          />
          <rect x="95" y="190" width="210" height="190" rx="28" className={art.shape} />
          <rect x="185" y="250" width="30" height="22" rx="5" className={art.ground} />
        </g>
      ) : null}
    </svg>
  );
}
