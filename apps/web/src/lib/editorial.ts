/** Pure helpers for editorial content, shared by the data layer and its tests. */

/** Same pattern as the API's page paths: lower-case words joined by hyphens, by slashes. */
const PAGE_PATH = /^[a-z0-9]+(-[a-z0-9]+)*(\/[a-z0-9]+(-[a-z0-9]+)*)*$/;
const SLUG = /^[a-z0-9]+(-[a-z0-9]+)*$/;
const MAX_LENGTH = 200;

/** A CMS page path below /pages, without the leading slash (`care/silk`). */
export function isPagePath(path: string): boolean {
  return path.length <= MAX_LENGTH && PAGE_PATH.test(path);
}

export function isSlug(slug: string): boolean {
  return slug.length <= MAX_LENGTH && SLUG.test(slug);
}

export interface Scheduled {
  readonly starts_at: string | null;
  readonly ends_at: string | null;
}

/** Whether a banner is inside its schedule at a given moment: start inclusive, end exclusive. */
export function isLive(banner: Scheduled, nowMs: number): boolean {
  const started = banner.starts_at === null || Date.parse(banner.starts_at) <= nowMs;
  const ended = banner.ends_at !== null && Date.parse(banner.ends_at) <= nowMs;
  return started && !ended;
}
