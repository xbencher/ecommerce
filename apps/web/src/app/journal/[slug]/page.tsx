import type { Metadata } from "next";
import { notFound, permanentRedirect } from "next/navigation";
import type { ReactNode } from "react";

import { Article } from "@/components/article";
import { JsonLd } from "@/components/json-ld";
import { env } from "@/env";
import { getRedirect } from "@/lib/catalog";
import { getPost, isSlug, type PublicPage } from "@/lib/content";
import { localPath, onSite } from "@/lib/routes";
import { articleLd, truncate, withSeo } from "@/lib/seo";

interface Props {
  readonly params: Promise<{ slug: string }>;
}

export function generateStaticParams(): { slug: string }[] {
  return [{ slug: "_" }];
}

async function load(slug: string): Promise<PublicPage> {
  if (!isSlug(slug)) notFound();
  const post = await getPost(slug);
  if (post === null) {
    const target = localPath((await getRedirect(`/journal/${slug}`)) ?? "");
    if (target === null) notFound();
    permanentRedirect(onSite(env.SITE_URL, target));
  }
  return post;
}

export async function generateMetadata(props: Props): Promise<Metadata> {
  const post = await load((await props.params).slug);
  const metadata = withSeo(post.seo, {
    title: post.title,
    description: truncate(post.excerpt.trim() === "" ? post.title : post.excerpt),
    path: post.url,
  });
  return {
    ...metadata,
    openGraph: {
      ...metadata.openGraph,
      type: "article",
      publishedTime: post.published_at,
      modifiedTime: post.updated_at,
    },
  };
}

export default async function JournalPostRoute(props: Props): Promise<ReactNode> {
  const post = await load((await props.params).slug);
  return (
    <>
      <Article
        page={post}
        dated
        crumbs={[
          { name: "Home", path: "/" },
          { name: "Journal", path: "/journal" },
          { name: post.title, path: post.url },
        ]}
      />
      <JsonLd data={articleLd(env.SITE_URL, env.BRAND_NAME, post)} />
    </>
  );
}
