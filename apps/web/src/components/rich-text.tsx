import Link from "next/link";
import type { ReactNode } from "react";

import type { RichNode } from "@/lib/catalog";
import { storefrontHref } from "@/lib/routes";

/**
 * Product copy from the API's typed node tree (no HTML is ever injected). Links to this site
 * use client navigation; external ones open as plain, no-referrer links.
 */
function Node({ node }: { readonly node: RichNode }): ReactNode {
  const children = node.children.map((child, index) => (
    // Rich text is static per render: position is a stable identity.
    <Node key={index} node={child} />
  ));
  const align = node.align ?? undefined;
  switch (node.type) {
    case "text":
      return node.text ?? "";
    case "line_break":
      return <br />;
    case "strong":
      return <strong>{children}</strong>;
    case "emphasis":
      return <em>{children}</em>;
    case "link": {
      const href = node.href ?? "";
      if (href.startsWith("/")) {
        return <Link href={storefrontHref(href)}>{children}</Link>;
      }
      return (
        <a href={href} rel="noopener noreferrer nofollow">
          {children}
        </a>
      );
    }
    case "paragraph":
      return <p>{children}</p>;
    case "heading":
      if (node.level === 3) return <h3 className="text-xl">{children}</h3>;
      if (node.level === 4) return <h4 className="text-lg">{children}</h4>;
      return <h2 className="text-2xl">{children}</h2>;
    case "bullet_list":
      return <ul className="list-disc pl-5">{children}</ul>;
    case "ordered_list":
      return <ol className="list-decimal pl-5">{children}</ol>;
    case "list_item":
      return <li>{children}</li>;
    case "blockquote":
      return <blockquote className="border-l-2 border-accent pl-4 italic">{children}</blockquote>;
    case "rule":
      return <hr className="border-border" />;
    case "table":
      return (
        <div className="overflow-x-auto">
          <table className="w-full text-left text-sm">{children}</table>
        </div>
      );
    case "table_head":
      return <thead className="label-caps text-fg-muted">{children}</thead>;
    case "table_body":
      return <tbody className="divide-y divide-border">{children}</tbody>;
    case "table_row":
      return <tr>{children}</tr>;
    case "table_header":
      return (
        <th scope="col" className="py-2 pr-4 font-normal" style={{ textAlign: align }}>
          {children}
        </th>
      );
    case "table_cell":
      return (
        <td className="py-2 pr-4" style={{ textAlign: align }}>
          {children}
        </td>
      );
  }
}

export function RichText({
  nodes,
  className,
}: {
  readonly nodes: readonly RichNode[];
  readonly className?: string;
}): ReactNode {
  if (nodes.length === 0) return null;
  return (
    <div className={className ?? "flex flex-col gap-4 leading-relaxed"}>
      {nodes.map((node, index) => (
        <Node key={index} node={node} />
      ))}
    </div>
  );
}
