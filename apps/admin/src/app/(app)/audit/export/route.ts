import { type NextRequest, NextResponse } from "next/server";

import { adminApi } from "@/lib/admin-api";

import { readFilters } from "../filters.ts";

/** The matching audit entries as CSV, fetched as the signed-in admin, never cached. */
export async function GET(request: NextRequest): Promise<NextResponse> {
  const { query } = readFilters(Object.fromEntries(request.nextUrl.searchParams));
  const result = await (
    await adminApi()
  )
    .GET("/admin/audit/export", { params: { query }, parseAs: "blob" })
    .catch(() => undefined);
  if (result === undefined) return new NextResponse(null, { status: 502 });
  if (result.data === undefined) {
    const status = result.response.status;
    return new NextResponse(null, { status: [401, 403, 422, 429].includes(status) ? status : 502 });
  }
  return new NextResponse(result.data, {
    headers: {
      "Content-Type": "text/csv; charset=utf-8",
      "Content-Disposition":
        result.response.headers.get("content-disposition") ??
        'attachment; filename="audit-log.csv"',
      "Cache-Control": "private, no-store",
      "X-Content-Type-Options": "nosniff",
    },
  });
}
