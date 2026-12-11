import {
  Bodoni_Moda,
  Cinzel,
  Great_Vibes,
  Pinyon_Script,
  Playfair_Display,
} from "next/font/google";

import { displayFont } from "@/app/fonts";

/**
 * The atelier's lettering fonts (the API's closed `FontFamily` list), self-hosted by next/font
 * at build time. Imported only by the customizer and shared-design routes, and not preloaded:
 * a face is downloaded when the preview first draws with it.
 */
const bodoni = Bodoni_Moda({ subsets: ["latin"], weight: "500", display: "swap", preload: false });
const pinyon = Pinyon_Script({
  subsets: ["latin"],
  weight: "400",
  display: "swap",
  preload: false,
});
const cinzel = Cinzel({ subsets: ["latin"], weight: "500", display: "swap", preload: false });
const playfair = Playfair_Display({
  subsets: ["latin"],
  weight: "500",
  display: "swap",
  preload: false,
});
const greatVibes = Great_Vibes({
  subsets: ["latin"],
  weight: "400",
  display: "swap",
  preload: false,
});

/** Font family name (as the API names it) -> the CSS font-family stack next/font generated. */
export const LETTERING_FONTS: Readonly<Record<string, string>> = {
  "Cormorant Garamond": displayFont.style.fontFamily,
  "Bodoni Moda": bodoni.style.fontFamily,
  "Pinyon Script": pinyon.style.fontFamily,
  Cinzel: cinzel.style.fontFamily,
  "Playfair Display": playfair.style.fontFamily,
  "Great Vibes": greatVibes.style.fontFamily,
};

/** The same fonts as class names, for showing each choice in its own face without inline styles. */
export const LETTERING_CLASSES: Readonly<Record<string, string>> = {
  "Cormorant Garamond": displayFont.className,
  "Bodoni Moda": bodoni.className,
  "Pinyon Script": pinyon.className,
  Cinzel: cinzel.className,
  "Playfair Display": playfair.className,
  "Great Vibes": greatVibes.className,
};
