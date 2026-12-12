import type { Schemas } from "@/lib/admin-api";

export type Placement = Schemas["BannerOut"]["placement"];

export const PLACEMENTS: Record<Placement, string> = {
  home_hero: "Homepage hero",
  editorial: "Editorial block",
  announcement_bar: "Announcement bar",
  category_header: "Category header",
};

export const PLACEMENT_KEYS: readonly Placement[] = [
  "home_hero",
  "editorial",
  "announcement_bar",
  "category_header",
];

/** "Live", "Scheduled", "Ended" or "Off", as the storefront would decide right now. */
export function bannerState(banner: Schemas["BannerOut"], now: Date): string {
  if (!banner.is_active) return "Off";
  const ends = banner.ends_at ?? null;
  const starts = banner.starts_at ?? null;
  if (ends !== null && new Date(ends) <= now) return "Ended";
  if (starts !== null && new Date(starts) > now) return "Scheduled";
  return "Live";
}
