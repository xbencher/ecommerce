import "server-only";

import { adminApi, adminProfile, can, type Schemas } from "@/lib/admin-api";

/** Categories coupon rules may name, or none when this admin cannot read categories. */
export async function ruleCategories(): Promise<readonly Schemas["CategoryOut"][]> {
  if (!can(await adminProfile(), "categories:read")) return [];
  const result = await (await adminApi()).GET("/admin/catalog/categories");
  return result.data ?? [];
}
