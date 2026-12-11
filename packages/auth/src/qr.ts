import "server-only";

import { create } from "qrcode";

export interface QrData {
  readonly size: number;
  /** SVG path of the dark modules: one element instead of hundreds of <rect>s. */
  readonly path: string;
}

/** Encoded on the server so the QR library never ships to the browser. */
export function qrPath(text: string): QrData {
  const { modules } = create(text, { errorCorrectionLevel: "M" });
  const segments: string[] = [];
  for (let row = 0; row < modules.size; row += 1) {
    for (let col = 0; col < modules.size; col += 1) {
      if (modules.data[row * modules.size + col] === 1) {
        segments.push(`M${String(col)} ${String(row)}h1v1h-1z`);
      }
    }
  }
  return { size: modules.size, path: segments.join("") };
}
