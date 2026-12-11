import Image from "next/image";
import type { ReactNode } from "react";

/**
 * A media-bucket image in the admin. `unoptimized`: the bucket already serves re-encoded,
 * immutable files, and staff screens do not need the optimiser's resize round-trip.
 */
export function Thumbnail({
  src,
  alt,
  size,
}: {
  readonly src: string | null;
  readonly alt: string;
  readonly size: number;
}): ReactNode {
  if (src === null) {
    return (
      <span
        aria-hidden="true"
        className="block shrink-0 bg-bg-subtle"
        style={{ width: size, height: size }}
      />
    );
  }
  return (
    <Image
      src={src}
      alt={alt}
      width={size}
      height={size}
      unoptimized
      className="shrink-0 object-cover"
      style={{ width: size, height: size }}
    />
  );
}
