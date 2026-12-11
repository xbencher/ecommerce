import type { ReactNode } from "react";

import type { JsonLdObject } from "@/lib/seo";

/**
 * Structured data as a text child: React writes <script> children raw and neutralises a
 * closing tag; `<` is escaped as well so no value can ever end the script element.
 */
export function JsonLd({ data }: { readonly data: JsonLdObject }): ReactNode {
  return (
    <script type="application/ld+json">{JSON.stringify(data).replaceAll("<", "\\u003c")}</script>
  );
}
