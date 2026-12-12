import type { Metadata } from "next";
import { notFound, permanentRedirect } from "next/navigation";
import type { ReactNode } from "react";

import { Article } from "@/components/article";
import { env } from "@/env";
import { getRedirect } from "@/lib/catalog";
import { getPage, isPagePath, type PublicPage } from "@/lib/content";
import { localPath, onSite } from "@/lib/routes";
import { truncate, withSeo } from "@/lib/seo";

interface Props {
  readonly params: Promise<{ path: string[] }>;
}

/** Not a valid page path, so it never names a page: builds never call the API. */
export function generateStaticParams(): { path: string[] }[] {
  return [{ path: ["_"] }];
}

/** The page at this URL, following a moved page with a permanent redirect. */
async function load(segments: readonly string[]): Promise<PublicPage> {
  const path = segments.join("/");
  if (!isPagePath(path)) notFound();
  const page = await getPage(path);
  if (page === null) {
    const target = localPath((await getRedirect(`/pages/${path}`)) ?? "");
    if (target === null) notFound();
    permanentRedirect(onSite(env.SITE_URL, target));
  }
  return page;
}

export async function generateMetadata(props: Props): Promise<Metadata> {
  const page = await load((await props.params).path);
  return withSeo(page.seo, {
    title: page.title,
    description: truncate(page.excerpt.trim() === "" ? page.title : page.excerpt),
    path: page.url,
  });
}

export default async function CmsPageRoute(props: Props): Promise<ReactNode> {
  const page = await load((await props.params).path);
  return (
    <Article
      page={page}
      dated={false}
      crumbs={[
        { name: "Home", path: "/" },
        { name: page.title, path: page.url },
      ]}
    />
  );
}
