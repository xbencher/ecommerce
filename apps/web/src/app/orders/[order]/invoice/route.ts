import { type NextRequest, NextResponse } from "next/server";

import { orderViewerApi } from "@/lib/orders";

/** The tax invoice PDF, for whoever may see the order (relayed, never cached). */
export async function GET(
  _request: NextRequest,
  context: RouteContext<"/orders/[order]/invoice">,
): Promise<NextResponse> {
  const { order } = await context.params;
  const api = await orderViewerApi(order);
  if (api === null) return new NextResponse(null, { status: 404 });
  const result = await api
    .GET("/orders/{order_id}/invoice", { params: { path: { order_id: order } }, parseAs: "blob" })
    .catch(() => undefined);
  if (result === undefined) return new NextResponse(null, { status: 502 });
  if (result.data === undefined) {
    return new NextResponse(null, { status: result.response.status === 404 ? 404 : 502 });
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
