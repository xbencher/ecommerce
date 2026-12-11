import { renderToStaticMarkup } from "react-dom/server";
import { describe, expect, it } from "vitest";

import type { RichNode } from "@/lib/catalog";

import { JsonLd } from "./json-ld.tsx";
import { RichText } from "./rich-text.tsx";

function node(
  type: RichNode["type"],
  children: RichNode[] = [],
  extra: Partial<RichNode> = {},
): RichNode {
  return { type, children, ...extra };
}

function text(value: string): RichNode {
  return node("text", [], { text: value });
}

describe("JsonLd", () => {
  it("cannot be broken out of by a value", () => {
    const html = renderToStaticMarkup(
      <JsonLd data={{ name: "</script><script>alert(1)</script>" }} />,
    );
    expect(html).not.toContain("</script><script>");
    expect(html.match(/<\/script>/g)).toHaveLength(1);
    expect(html).toContain("\\u003c/script>");
  });
});

describe("RichText", () => {
  it("renders the node tree as elements, escaping text", () => {
    const html = renderToStaticMarkup(
      <RichText
        nodes={[
          node("heading", [text("Care")], { level: 3 }),
          node("paragraph", [text("<b>dry</b> clean "), node("strong", [text("only")])]),
          node("bullet_list", [node("list_item", [text("Cool iron")])]),
        ]}
      />,
    );
    expect(html).toContain('<h3 class="text-xl">Care</h3>');
    expect(html).toContain("&lt;b&gt;dry&lt;/b&gt; clean <strong>only</strong>");
    expect(html).toContain("<li>Cool iron</li>");
  });

  it("links internally and marks external links", () => {
    const html = renderToStaticMarkup(
      <RichText
        nodes={[
          node("paragraph", [
            node("link", [text("guide")], { href: "/bandanas" }),
            node("link", [text("atelier")], { href: "https://atelier.example/" }),
          ]),
        ]}
      />,
    );
    expect(html).toContain('href="/bandanas"');
    expect(html).toContain('href="https://atelier.example/" rel="noopener noreferrer nofollow"');
  });

  it("renders nothing for empty copy", () => {
    expect(renderToStaticMarkup(<RichText nodes={[]} />)).toBe("");
  });
});
