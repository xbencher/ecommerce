"use server";

import type { FormState } from "@repo/auth/forms";
import { z } from "zod";

import { all, checked, mutate, text, whole } from "@/lib/mutation";
import { seoInput, seoSchema, SEO_INVALID } from "@/lib/seo-form";

/** Content as the signed-in admin: CMS pages, journal posts, FAQs and redirects. */

const uuid = z.uuid();
const version = z.iso.datetime({ offset: true });
const segment = "[a-z0-9]+(-[a-z0-9]+)*";
const pagePath = z
  .string()
  .regex(new RegExp(`^/${segment}(/${segment})*$`))
  .max(200);
const slug = z
  .string()
  .regex(new RegExp(`^${segment}$`))
  .max(120);
const markdown = z.string().max(20_000);
const PAGES = "/content/pages";
const JOURNAL = "/content/journal";
const FAQS = "/content/faqs";
const REDIRECTS = "/content/redirects";

const common = {
  title: z.string().min(1).max(200),
  excerpt: z.string().max(500),
  body: markdown,
  status: z.enum(["draft", "published"]),
};
const pageSchema = z.object({ path: pagePath, ...common });
const postSchema = z.object({ slug, ...common });

function commonFields(form: FormData): Record<string, unknown> {
  return {
    title: text(form, "title"),
    excerpt: text(form, "excerpt"),
    body: text(form, "body"),
    status: checked(form, "published") ? "published" : "draft",
  };
}

/** "/about" or "about" both mean /about. */
function readPath(form: FormData): string {
  const value = text(form, "path").toLowerCase();
  return value.startsWith("/") ? value : `/${value}`;
}

const PAGE_INVALID =
  "Give the page a title and an address of lowercase words joined by hyphens, e.g. /about or /legal/privacy.";
const POST_INVALID = "Give the post a title and a URL slug, e.g. inside-the-atelier.";

export async function createPage(previous: FormState, form: FormData): Promise<FormState> {
  return mutate(previous, form, {
    schema: pageSchema,
    read: (f) => ({ path: readPath(f), ...commonFields(f) }),
    invalid: PAGE_INVALID,
    call: (api, body) => api.POST("/admin/content/pages", { body }),
    revalidate: [PAGES],
    next: (made) => `${PAGES}/${made.id}`,
  });
}

export async function updatePage(
  id: string,
  previous: FormState,
  form: FormData,
): Promise<FormState> {
  return mutate(previous, form, {
    schema: z.object({ value: pageSchema, version }),
    read: (f) => ({
      value: { path: readPath(f), ...commonFields(f) },
      version: text(f, "version"),
    }),
    invalid: PAGE_INVALID,
    call: (api, body) =>
      api.PUT("/admin/content/pages/{page_id}", {
        params: { path: { page_id: uuid.parse(id) } },
        body,
      }),
    revalidate: [PAGES, `${PAGES}/${id}`],
  });
}

export async function deletePage(
  id: string,
  previous: FormState,
  form: FormData,
): Promise<FormState> {
  return mutate(previous, form, {
    schema: z.object({}),
    read: () => ({}),
    invalid: "",
    call: (api) =>
      api.DELETE("/admin/content/pages/{page_id}", {
        params: { path: { page_id: uuid.parse(id) } },
      }),
    revalidate: [PAGES],
    redirectTo: PAGES,
  });
}

export async function setPageSeo(
  id: string,
  previous: FormState,
  form: FormData,
): Promise<FormState> {
  return mutate(previous, form, {
    schema: seoSchema,
    read: seoInput,
    invalid: SEO_INVALID,
    call: (api, body) =>
      api.PUT("/admin/content/pages/{page_id}/seo", {
        params: { path: { page_id: uuid.parse(id) } },
        body,
      }),
    revalidate: [`${PAGES}/${id}`],
    notice: "SEO saved.",
  });
}

export async function createPost(previous: FormState, form: FormData): Promise<FormState> {
  return mutate(previous, form, {
    schema: postSchema,
    read: (f) => ({ slug: text(f, "slug"), ...commonFields(f) }),
    invalid: POST_INVALID,
    call: (api, body) => api.POST("/admin/content/journal", { body }),
    revalidate: [JOURNAL],
    next: (made) => `${JOURNAL}/${made.id}`,
  });
}

export async function updatePost(
  id: string,
  previous: FormState,
  form: FormData,
): Promise<FormState> {
  return mutate(previous, form, {
    schema: z.object({ value: postSchema, version }),
    read: (f) => ({
      value: { slug: text(f, "slug"), ...commonFields(f) },
      version: text(f, "version"),
    }),
    invalid: POST_INVALID,
    call: (api, body) =>
      api.PUT("/admin/content/journal/{post_id}", {
        params: { path: { post_id: uuid.parse(id) } },
        body,
      }),
    revalidate: [JOURNAL, `${JOURNAL}/${id}`],
  });
}

export async function deletePost(
  id: string,
  previous: FormState,
  form: FormData,
): Promise<FormState> {
  return mutate(previous, form, {
    schema: z.object({}),
    read: () => ({}),
    invalid: "",
    call: (api) =>
      api.DELETE("/admin/content/journal/{post_id}", {
        params: { path: { post_id: uuid.parse(id) } },
      }),
    revalidate: [JOURNAL],
    redirectTo: JOURNAL,
  });
}

export async function setPostSeo(
  id: string,
  previous: FormState,
  form: FormData,
): Promise<FormState> {
  return mutate(previous, form, {
    schema: seoSchema,
    read: seoInput,
    invalid: SEO_INVALID,
    call: (api, body) =>
      api.PUT("/admin/content/journal/{post_id}/seo", {
        params: { path: { post_id: uuid.parse(id) } },
        body,
      }),
    revalidate: [`${JOURNAL}/${id}`],
    notice: "SEO saved.",
  });
}

// ---------------------------------------------------------------- FAQs

const faqSchema = z.object({
  topic: slug.max(60),
  question: z.string().min(1).max(300),
  answer: z.string().min(1).max(20_000),
  is_published: z.boolean(),
});

function faq(form: FormData): unknown {
  return {
    topic: text(form, "topic").toLowerCase(),
    question: text(form, "question"),
    answer: text(form, "answer"),
    is_published: checked(form, "is_published"),
  };
}

const FAQ_INVALID = "Give a topic (e.g. care or delivery), a question and an answer.";

export async function createFaq(previous: FormState, form: FormData): Promise<FormState> {
  return mutate(previous, form, {
    schema: faqSchema,
    read: faq,
    invalid: FAQ_INVALID,
    call: (api, body) => api.POST("/admin/content/faqs", { body }),
    revalidate: [FAQS],
    notice: "Question added.",
  });
}

export async function updateFaq(
  id: string,
  previous: FormState,
  form: FormData,
): Promise<FormState> {
  return mutate(previous, form, {
    schema: z.object({ value: faqSchema, version }),
    read: (f) => ({ value: faq(f), version: text(f, "version") }),
    invalid: FAQ_INVALID,
    call: (api, body) =>
      api.PUT("/admin/content/faqs/{faq_id}", {
        params: { path: { faq_id: uuid.parse(id) } },
        body,
      }),
    revalidate: [FAQS],
  });
}

export async function deleteFaq(
  id: string,
  previous: FormState,
  form: FormData,
): Promise<FormState> {
  return mutate(previous, form, {
    schema: z.object({}),
    read: () => ({}),
    invalid: "",
    call: (api) =>
      api.DELETE("/admin/content/faqs/{faq_id}", { params: { path: { faq_id: uuid.parse(id) } } }),
    revalidate: [FAQS],
    notice: "Question deleted.",
  });
}

export async function reorderFaqs(previous: FormState, form: FormData): Promise<FormState> {
  return mutate(previous, form, {
    schema: z.object({ topic: slug.max(60), ids: z.array(uuid).max(500) }),
    read: (f) => ({ topic: text(f, "topic"), ids: all(f, "ids") }),
    invalid: "That order could not be read. Reload and try again.",
    call: (api, body) => api.PUT("/admin/content/faqs/order", { body }),
    revalidate: [FAQS],
    notice: "Order saved.",
  });
}

// ---------------------------------------------------------------- redirects

const redirectSchema = z.object({
  from_path: z
    .string()
    .regex(/^\/[^/\s?#][^\s?#]*$/)
    .max(512),
  to_path: z
    .string()
    .regex(/^(\/[^/\s][^\s]*|\/|https:\/\/[^\s]+)$/)
    .max(2048),
  status_code: z.union([z.literal(301), z.literal(302), z.literal(307), z.literal(308)]),
  is_active: z.boolean(),
});

function redirect(form: FormData): unknown {
  return {
    from_path: text(form, "from_path"),
    to_path: text(form, "to_path"),
    status_code: whole(form, "status_code"),
    is_active: checked(form, "is_active"),
  };
}

const REDIRECT_INVALID =
  "From must be a site path like /old-page; To a site path or an https:// address.";

export async function createRedirect(previous: FormState, form: FormData): Promise<FormState> {
  return mutate(previous, form, {
    schema: redirectSchema,
    read: redirect,
    invalid: REDIRECT_INVALID,
    call: (api, body) => api.POST("/admin/content/redirects", { body }),
    revalidate: [REDIRECTS],
    notice: "Redirect added.",
  });
}

export async function updateRedirect(
  id: string,
  previous: FormState,
  form: FormData,
): Promise<FormState> {
  return mutate(previous, form, {
    schema: z.object({ value: redirectSchema, version }),
    read: (f) => ({ value: redirect(f), version: text(f, "version") }),
    invalid: REDIRECT_INVALID,
    call: (api, body) =>
      api.PUT("/admin/content/redirects/{redirect_id}", {
        params: { path: { redirect_id: uuid.parse(id) } },
        body,
      }),
    revalidate: [REDIRECTS],
  });
}

export async function deleteRedirect(
  id: string,
  previous: FormState,
  form: FormData,
): Promise<FormState> {
  return mutate(previous, form, {
    schema: z.object({}),
    read: () => ({}),
    invalid: "",
    call: (api) =>
      api.DELETE("/admin/content/redirects/{redirect_id}", {
        params: { path: { redirect_id: uuid.parse(id) } },
      }),
    revalidate: [REDIRECTS],
    notice: "Redirect deleted.",
  });
}
