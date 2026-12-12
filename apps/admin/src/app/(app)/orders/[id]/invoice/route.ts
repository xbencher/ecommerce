import { type NextRequest, NextResponse } from "next/server";

import { adminApi } from "@/lib/admin-api";

/** The tax invoice PDF, fetched as the signed-in admin (orders:invoice), never cached. */
export async function GET(
  _request: NextRequest,
  context: RouteContext<"/orders/[id]/invoice">,
): Promise<NextResponse> {
  const { id } = await context.params;
  if (!/^[0-9a-f-]{36}$/.test(id)) return new NextResponse(null, { status: 404 });
  const result = await (
    await adminApi()
  )
    .GET("/admin/orders/{order_id}/invoice", {
      params: { path: { order_id: id } },
      parseAs: "blob",
    })
    .catch(() => undefined);
  if (result === undefined) return new NextResponse(null, { status: 502 });
  if (result.data === undefined) {
    const status = result.response.status;
    return new NextResponse(null, { status: [401, 403, 404].includes(status) ? status : 502 });
  }
  return new NextResponse(result.data, {
    headers: {
      "Content-Type": "application/pdf",
      "Content-Disposition":
        result.response.headers.get("content-disposition") ?? 'attachment; filename="invoice.pdf"',
      "Cache-Control": "private, no-store",
      "X-Content-Type-Options": "nosniff",
    },
  });
}
