import { type NextRequest, NextResponse } from "next/server";

import { adminApi } from "@/lib/admin-api";

/**
 * The print-ready bundle: the API checks orders:export, records the download in the audit log
 * and returns a link valid for a few minutes, which the browser follows straight away.
 */
export async function GET(
  _request: NextRequest,
  context: RouteContext<"/designs/[id]/print-file">,
): Promise<NextResponse> {
  const { id } = await context.params;
  if (!/^[0-9a-f-]{36}$/.test(id)) return new NextResponse(null, { status: 404 });
  const result = await (
    await adminApi()
  )
    .POST("/admin/designs/{review_id}/print-file", { params: { path: { review_id: id } } })
    .catch(() => undefined);
  if (result?.data === undefined) {
    const status = result?.response.status ?? 502;
    return new NextResponse(null, { status: [401, 403, 404].includes(status) ? status : 502 });
  }
  const response = NextResponse.redirect(result.data.url, 303);
  response.headers.set("Cache-Control", "private, no-store");
  response.headers.set("Referrer-Policy", "no-referrer");
  return response;
}
