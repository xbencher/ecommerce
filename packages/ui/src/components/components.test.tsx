import { renderToStaticMarkup } from "react-dom/server";
import { describe, expect, it } from "vitest";

import { Dialog, Drawer } from "./modal.tsx";
import {
  Badge,
  Button,
  Checkbox,
  Input,
  ProductCard,
  Select,
  Skeleton,
  SwatchGroup,
  Textarea,
  buttonClassName,
} from "../index.ts";

describe("Button", () => {
  it("defaults to type=button so it never submits a form by accident", () => {
    expect(renderToStaticMarkup(<Button>Add to bag</Button>)).toContain('type="button"');
  });

  it("marks loading buttons busy and disabled", () => {
    const html = renderToStaticMarkup(<Button loading>Paying</Button>);
    expect(html).toContain('aria-busy="true"');
    expect(html).toContain("disabled");
  });

  it("keeps a 44px minimum touch target in every size", () => {
    expect(buttonClassName({ size: "md" })).toContain("min-h-11");
    expect(buttonClassName({ size: "lg" })).toContain("min-h-13");
  });
});

describe("Input", () => {
  it("links label, hint and error", () => {
    const html = renderToStaticMarkup(
      <Input label="Email" type="email" hint="For your receipt" error="Enter a valid email" />,
    );
    const id = /<input[^>]* id="([^"]+)"/.exec(html)?.[1];
    expect(id).toBeDefined();
    expect(html).toContain(`for="${id ?? ""}"`);
    expect(html).toContain(`aria-describedby="${id ?? ""}-hint ${id ?? ""}-error"`);
    expect(html).toContain('aria-invalid="true"');
  });

  it("omits aria-describedby and aria-invalid when there is nothing to describe", () => {
    const html = renderToStaticMarkup(<Input label="Name" />);
    expect(html).not.toContain("aria-describedby=");
    expect(html).not.toContain("aria-invalid=");
  });
});

describe("Select", () => {
  it("renders a labelled native select with a placeholder option", () => {
    const html = renderToStaticMarkup(
      <Select
        label="Size"
        placeholder="Choose a size"
        options={[
          { value: "s", label: "Small" },
          { value: "l", label: "Large", disabled: true },
        ]}
      />,
    );
    expect(html).toMatch(/<label for="[^"]+"[^>]*>Size<\/label>/);
    expect(html).toContain('<option value="">Choose a size</option>');
    expect(html).toContain('<option value="l" disabled="">Large</option>');
  });
});

describe("SwatchGroup", () => {
  it("is a fieldset of named radios with SVG colour fills and no inline styles", () => {
    const html = renderToStaticMarkup(
      <SwatchGroup
        legend="Colour"
        name="colour"
        defaultValue="noir"
        options={[
          { kind: "color", value: "noir", label: "Noir", hex: "#0B0B0C" },
          { kind: "color", value: "bordeaux", label: "Bordeaux", hex: "#5A1E2B" },
        ]}
      />,
    );
    expect(html).toContain("<fieldset");
    expect(html).toContain("<legend");
    expect(html.match(/type="radio"/g)).toHaveLength(2);
    expect(html).toContain('fill="#5A1E2B"');
    expect(html).not.toContain("style=");
    const checked = html.match(/<input[^>]*checked=""[^>]*>/g) ?? [];
    expect(checked).toHaveLength(1);
    expect(checked[0]).toContain('value="noir"');
  });
});

describe("Badge and Skeleton", () => {
  it("renders badge text and hides skeletons from assistive tech", () => {
    expect(renderToStaticMarkup(<Badge tone="sale">Sale</Badge>)).toContain("bg-sale");
    expect(renderToStaticMarkup(<Skeleton />)).toContain('aria-hidden="true"');
  });
});

describe("ProductCard", () => {
  const base = {
    href: "/bandanas/silk-paisley-noir",
    name: "Silk Paisley Noir",
    price: { amountMinor: 1_250_000, currency: "INR" },
    image: { src: "/p.jpg", alt: "Black silk bandana", width: 800, height: 1000 },
  } as const;

  it("renders name, link, price and image alt", () => {
    const html = renderToStaticMarkup(<ProductCard {...base} />);
    expect(html).toContain('href="/bandanas/silk-paisley-noir"');
    expect(html).toContain("Silk Paisley Noir");
    expect(html).toContain("₹12,500");
    expect(html).toContain('alt="Black silk bandana"');
    expect(html).toContain('loading="lazy"');
    expect(html).not.toContain(">Sale<");
  });

  it("shows sale pricing only when the compare-at price is higher", () => {
    const sale = renderToStaticMarkup(
      <ProductCard {...base} compareAtPrice={{ amountMinor: 1_500_000, currency: "INR" }} />,
    );
    expect(sale).toContain(">Sale<");
    expect(sale).toContain("₹15,000");
    const notSale = renderToStaticMarkup(
      <ProductCard {...base} compareAtPrice={{ amountMinor: 1_000_000, currency: "INR" }} />,
    );
    expect(notSale).not.toContain(">Sale<");
  });

  it("keeps its shape without an image and marks starting prices", () => {
    const html = renderToStaticMarkup(<ProductCard {...base} image={null} priceFrom />);
    expect(html).not.toContain("<img");
    expect(html).toContain('aria-hidden="true" class="aspect-[3/4]');
    expect(html).toContain("From ₹12,500");
  });

  it("fades in a decorative second photo and summarises colours and sizes", () => {
    const html = renderToStaticMarkup(
      <ProductCard
        {...base}
        hoverImage={{ src: "/p2.jpg", alt: "Worn", width: 800, height: 1000 }}
        options={[
          {
            name: "Colour",
            kind: "color",
            values: ["Noir", "Ivory", "Bordeaux", "Camel", "Forest", "Navy"].map((label) => ({
              label,
              hexColor: "#000000",
            })),
          },
          {
            name: "Size",
            kind: "select",
            values: [
              { label: "S", hexColor: null },
              { label: "M", hexColor: null },
            ],
          },
        ]}
      />,
    );
    // The hover photo repeats the product: hidden from assistive tech, alt text left empty.
    expect(html).toMatch(
      /<img[^>]*alt=""[^>]*aria-hidden="true"|<img[^>]*aria-hidden="true"[^>]*alt=""/u,
    );
    expect(html).not.toContain('alt="Worn"');
    expect(html).toContain("Colour: Noir, Ivory, Bordeaux, Camel, Forest, Navy");
    expect(html.match(/title="/gu)).toHaveLength(5);
    expect(html).toContain("+1");
    expect(html).toContain("S · M");
  });

  it("has no hover photo or option row by default", () => {
    const html = renderToStaticMarkup(<ProductCard {...base} />);
    expect(html.match(/<img/gu)).toHaveLength(1);
    expect(html).not.toContain(" · ");
  });
});

describe("Dialog and Drawer", () => {
  const noop = (): void => undefined;

  it("render a labelled native dialog", () => {
    const html = renderToStaticMarkup(
      <Dialog
        open={false}
        onClose={noop}
        title="Remove item?"
        description="This cannot be undone."
      />,
    );
    expect(html).toContain("<dialog");
    expect(html).toContain('data-placement="center"');
    expect(html).toMatch(/aria-labelledby="([^"]+)".*<h2 id="\1"/s);
    expect(html).toContain('aria-label="Close"');
  });

  it("places drawers on the requested side", () => {
    expect(
      renderToStaticMarkup(<Drawer open={false} onClose={noop} title="Bag" side="left" />),
    ).toContain('data-placement="left"');
  });
});

describe("Textarea", () => {
  it("links its label and announces errors", () => {
    const html = renderToStaticMarkup(<Textarea label="Description" error="Too long" />);
    const id = /<textarea[^>]* id="([^"]+)"/.exec(html)?.[1];
    expect(html).toContain(`for="${id ?? ""}"`);
    expect(html).toContain('aria-invalid="true"');
    expect(html).toContain(`aria-describedby="${id ?? ""}-error"`);
  });
});

describe("Checkbox", () => {
  it("wraps the box in its label and links the hint", () => {
    const html = renderToStaticMarkup(<Checkbox label="Required" hint="Must be set to publish" />);
    expect(html).toMatch(/<label[^>]*><input[^>]*type="checkbox"/);
    expect(html).toMatch(/aria-describedby="[^"]+-hint"/);
  });
});
