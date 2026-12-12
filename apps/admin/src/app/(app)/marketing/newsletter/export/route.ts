import { type NextRequest, NextResponse } from "next/server";
import { z } from "zod";

import { adminApi } from "@/lib/admin-api";

const query = z.object({
  status: z.enum(["pending", "subscribed", "unsubscribed"]).nullable().catch(null),
  q: z.string().trim().min(1).max(120).nullable().catch(null),
});

/** The subscriber CSV, fetched as the signed-in admin (newsletter:manage), never cached. */
export async function GET(request: NextRequest): Promise<NextResponse> {
  const filters = query.parse({
    status: request.nextUrl.searchParams.get("status"),
    q: request.nextUrl.searchParams.get("q"),
  });
  const result = await (
    await adminApi()
  )
    .GET("/admin/marketing/newsletter/export", {
      params: { query: filters },
      parseAs: "blob",
    })
    .catch(() => undefined);
  if (result === undefined) return new NextResponse(null, { status: 502 });
  if (result.data === undefined) {
    const status = result.response.status;
    return new NextResponse(null, { status: [401, 403, 429].includes(status) ? status : 502 });
  }
  return new NextResponse(result.data, {
    headers: {
      "Content-Type": "text/csv; charset=utf-8",
      "Content-Disposition":
        result.response.headers.get("content-disposition") ??
        'attachment; filename="newsletter.csv"',
      "Cache-Control": "private, no-store",
      "X-Content-Type-Options": "nosniff",
    },
  });
}
