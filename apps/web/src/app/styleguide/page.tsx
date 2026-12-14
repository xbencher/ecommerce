import {
  Badge,
  Button,
  buttonClassName,
  contrastRatio,
  Input,
  ProductCard,
  Select,
  Skeleton,
  SwatchGroup,
  type SwatchOption,
  type ThemeName,
} from "@repo/ui";
import {
  contrastRequirements,
  palette,
  themeNames,
  themes,
  type PaletteName,
} from "@repo/ui/tokens";
import { ToastProvider } from "@repo/ui/toast";
import type { Metadata } from "next";
import Link from "next/link";
import type { ReactNode } from "react";

import { InteractiveDemos } from "./interactive-demos.tsx";

export const metadata: Metadata = {
  title: "Styleguide",
  description: "Design tokens and components of the storefront design system.",
  alternates: { canonical: "/styleguide" },
  // Internal reference page: reachable, but never indexed or listed in the sitemap.
  robots: { index: false, follow: false },
};

const themeLabel: Record<ThemeName, string> = {
  ivory: "Ivory",
  noir: "Noir",
  street: "Street (storefront)",
  ink: "Ink (storefront bands)",
};

const colourSwatches: readonly SwatchOption[] = [
  { kind: "color", value: "onyx", label: "Onyx", hex: palette.onyx },
  { kind: "color", value: "ivory", label: "Ivory", hex: palette.ivory },
  { kind: "color", value: "bordeaux", label: "Bordeaux", hex: palette.bordeaux },
  { kind: "color", value: "champagne", label: "Champagne", hex: palette.champagne },
  { kind: "color", value: "taupe", label: "Taupe", hex: palette.taupe, disabled: true },
];

const textureSwatches: readonly SwatchOption[] = [
  {
    kind: "texture",
    value: "silk",
    label: "Mulberry silk",
    imageSrc: "/styleguide/texture-silk.png",
  },
  {
    kind: "texture",
    value: "wool",
    label: "Herringbone wool",
    imageSrc: "/styleguide/texture-wool.png",
  },
];

function Section({
  id,
  title,
  children,
}: {
  readonly id: string;
  readonly title: string;
  readonly children: ReactNode;
}): ReactNode {
  return (
    <section
      aria-labelledby={id}
      className="flex flex-col gap-6 border-t border-border-subtle pt-12"
    >
      <h2 id={id} className="text-3xl">
        {title}
      </h2>
      {children}
    </section>
  );
}

/** Renders the same content in both themes, side by side. */
function ThemePanels({
  children,
}: {
  readonly children: (theme: ThemeName) => ReactNode;
}): ReactNode {
  return (
    <div className="grid border border-border-subtle lg:grid-cols-2">
      {themeNames.map((theme) => (
        <div key={theme} data-theme={theme} className="flex flex-col gap-8 p-6 sm:p-10">
          <p className="label-caps text-fg-muted">{themeLabel[theme]}</p>
          {children(theme)}
        </div>
      ))}
    </div>
  );
}

function PaletteChip({ name }: { readonly name: PaletteName }): ReactNode {
  return (
    <li className="flex items-center gap-4">
      <svg
        aria-hidden="true"
        viewBox="0 0 48 48"
        className="size-12 shrink-0 border border-border-subtle"
      >
        <rect width="48" height="48" fill={palette[name]} />
      </svg>
      <div className="flex flex-col">
        <span className="text-sm text-fg">{name}</span>
        <span className="font-mono text-xs text-fg-muted">{palette[name]}</span>
      </div>
    </li>
  );
}

function ContrastTable({ theme }: { readonly theme: ThemeName }): ReactNode {
  return (
    <table className="w-full text-left text-sm">
      <caption className="sr-only">WCAG 2.2 AA contrast, {themeLabel[theme]} theme</caption>
      <thead>
        <tr className="border-b border-border-strong">
          <th scope="col" className="label-caps py-2 pr-4 font-medium">
            Pair
          </th>
          <th scope="col" className="label-caps py-2 pr-4 font-medium">
            Ratio
          </th>
          <th scope="col" className="label-caps py-2 font-medium">
            AA
          </th>
        </tr>
      </thead>
      <tbody>
        {contrastRequirements.map((requirement) => {
          const ratio = contrastRatio(
            palette[themes[theme][requirement.fg]],
            palette[themes[theme][requirement.bg]],
          );
          const passes = ratio >= requirement.min;
          return (
            <tr
              key={`${requirement.fg}/${requirement.bg}`}
              className="border-b border-border-subtle"
            >
              <th scope="row" className="py-2 pr-4 font-normal">
                {requirement.fg} on {requirement.bg}
                <span className="block text-xs text-fg-muted">{requirement.use}</span>
              </th>
              <td className="py-2 pr-4 font-mono">{ratio.toFixed(2)}:1</td>
              <td className={passes ? "py-2 text-success" : "py-2 text-error"}>
                {passes ? "Pass" : "Fail"} (≥ {requirement.min})
              </td>
            </tr>
          );
        })}
      </tbody>
    </table>
  );
}

export default function StyleguidePage(): ReactNode {
  const paletteNames = Object.keys(palette).filter((name): name is PaletteName => name in palette);

  return (
    <main id="main" className="mx-auto flex max-w-7xl flex-col gap-16 px-4 py-16 sm:px-8 lg:py-24">
      <header className="flex flex-col gap-4">
        <p className="label-caps text-fg-muted">Design system</p>
        <h1 className="text-5xl sm:text-6xl">Styleguide</h1>
        <p className="max-w-2xl text-fg-muted">
          Tokens and components shared by the storefront and the admin portal. Every pairing below
          is verified against WCAG 2.2 AA in CI.
        </p>
      </header>

      <Section id="palette" title="Palette">
        <ul className="grid grid-cols-1 gap-6 sm:grid-cols-2 lg:grid-cols-4">
          {paletteNames.map((name) => (
            <PaletteChip key={name} name={name} />
          ))}
        </ul>
      </Section>

      <Section id="contrast" title="Contrast">
        <ThemePanels>{(theme) => <ContrastTable theme={theme} />}</ThemePanels>
      </Section>

      <Section id="typography" title="Typography">
        <ThemePanels>
          {() => (
            <>
              <p className="font-display text-6xl leading-none">Atelier</p>
              <p className="font-display text-3xl">Silk, cashmere and leather, made to order.</p>
              <p className="label-caps text-fg-muted">New season · Mufflers</p>
              <p className="max-w-prose">
                Each piece is cut and finished by hand. Personalise it with your colours, a monogram
                or your own artwork — our atelier reviews every design before production.
              </p>
              <p className="text-sm text-fg-muted">Secondary text for details and captions.</p>
              <p>
                <Link href="/styleguide">An inline link</Link> within body copy.
              </p>
            </>
          )}
        </ThemePanels>
      </Section>

      <Section id="buttons" title="Buttons and badges">
        <ThemePanels>
          {() => (
            <>
              <div className="flex flex-wrap items-center gap-4">
                <Button>Add to bag</Button>
                <Button variant="secondary">Personalise</Button>
                <Button variant="ghost">Save design</Button>
              </div>
              <div className="flex flex-wrap items-center gap-4">
                <Button size="lg">Checkout</Button>
                <Button loading>Paying</Button>
                <Button disabled>Sold out</Button>
                <Link href="/styleguide" className={buttonClassName({ variant: "secondary" })}>
                  Link styled as button
                </Link>
              </div>
              <div className="flex flex-wrap items-center gap-3">
                <Badge tone="sale">Sale</Badge>
                <Badge tone="accent">Made to order</Badge>
                <Badge>New</Badge>
              </div>
            </>
          )}
        </ThemePanels>
      </Section>

      <Section id="forms" title="Form fields">
        <ThemePanels>
          {() => (
            <div className="grid gap-6 sm:grid-cols-2">
              <Input label="Full name" autoComplete="name" placeholder="Aanya Kapoor" />
              <Input
                label="Email"
                type="email"
                autoComplete="email"
                hint="We send your receipt here."
              />
              <Input
                label="Monogram"
                defaultValue="A.K.!"
                maxLength={4}
                error="Use letters and full stops only."
              />
              <Select
                label="Size"
                placeholder="Choose a size"
                options={[
                  { value: "70", label: "70 × 70 cm" },
                  { value: "90", label: "90 × 90 cm" },
                  { value: "140", label: "140 × 140 cm", disabled: true },
                ]}
              />
            </div>
          )}
        </ThemePanels>
      </Section>

      <Section id="swatches" title="Swatches">
        <ThemePanels>
          {(theme) => (
            <>
              <SwatchGroup
                legend="Colour"
                name={`colour-${theme}`}
                options={colourSwatches}
                defaultValue="bordeaux"
              />
              <SwatchGroup
                legend="Material"
                name={`material-${theme}`}
                options={textureSwatches}
                defaultValue="silk"
                showLabels
              />
            </>
          )}
        </ThemePanels>
      </Section>

      <Section id="product-card" title="Product card">
        <ThemePanels>
          {() => (
            <div className="grid grid-cols-2 gap-x-4 gap-y-10">
              <ProductCard
                href="/styleguide"
                name="Silk Paisley Noir"
                eyebrow="Bandanas"
                price={{ amountMinor: 1_250_000, currency: "INR" }}
                image={{
                  src: "/styleguide/sample-product.png",
                  alt: "Bordeaux silk bandana folded on an ivory backdrop",
                  width: 800,
                  height: 1000,
                }}
                customizable
                sizes="(min-width: 1024px) 20vw, 45vw"
              />
              <ProductCard
                href="/styleguide"
                name="Cashmere Muffler"
                eyebrow="Mufflers"
                price={{ amountMinor: 1_800_000, currency: "INR" }}
                compareAtPrice={{ amountMinor: 2_400_000, currency: "INR" }}
                image={{
                  src: "/styleguide/sample-product.png",
                  alt: "Cashmere muffler in bordeaux on an ivory backdrop",
                  width: 800,
                  height: 1000,
                }}
                sizes="(min-width: 1024px) 20vw, 45vw"
              />
            </div>
          )}
        </ThemePanels>
      </Section>

      <Section id="loading" title="Loading states">
        <ThemePanels>
          {() => (
            <div aria-busy="true" className="grid grid-cols-2 gap-4">
              <span className="sr-only">Loading products</span>
              {[0, 1].map((index) => (
                <div key={index} className="flex flex-col gap-3">
                  <Skeleton shape="block" className="aspect-[4/5]" />
                  <Skeleton className="w-1/3" />
                  <Skeleton className="w-2/3" />
                </div>
              ))}
            </div>
          )}
        </ThemePanels>
      </Section>

      <Section id="overlays" title="Dialog, drawer and toast">
        <ToastProvider>
          <ThemePanels>{(theme) => <InteractiveDemos theme={theme} />}</ThemePanels>
        </ToastProvider>
      </Section>
    </main>
  );
}
