import { connection } from "next/server";

/** Liveness probe used by the container healthcheck; reveals nothing about internals. */
export async function GET(): Promise<Response> {
  // Answer from the running server on every call, never from a build-time snapshot.
  await connection();
  return Response.json({ status: "ok" }, { headers: { "Cache-Control": "no-store" } });
}
