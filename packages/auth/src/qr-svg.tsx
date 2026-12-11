import type { ReactNode } from "react";

const QUIET_ZONE = 4;

export interface QrSvgProps {
  readonly size: number;
  readonly path: string;
  readonly label: string;
}

/** Renders a QR symbol computed by `qrPath`; always dark-on-white for reliable scanning. */
export function QrSvg({ size, path, label }: QrSvgProps): ReactNode {
  const extent = String(size + QUIET_ZONE * 2);
  const origin = String(-QUIET_ZONE);
  return (
    <svg
      viewBox={`${origin} ${origin} ${extent} ${extent}`}
      role="img"
      aria-label={label}
      className="size-56 bg-white text-black"
      shapeRendering="crispEdges"
    >
      <path d={path} fill="currentColor" />
    </svg>
  );
}
