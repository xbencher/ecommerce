export const dynamic = "force-dynamic";

/** Liveness probe used by the container healthcheck; reveals nothing about internals. */
export function GET(): Response {
  return Response.json({ status: "ok" }, { headers: { "Cache-Control": "no-store" } });
}
