import { describe, expect, expectTypeOf, it } from "vitest";

import { createApiClient, type components } from "./index.ts";

describe("createApiClient", () => {
  it("calls the typed liveness endpoint on the configured origin", async () => {
    const requested: string[] = [];
    const client = createApiClient(new URL("https://api.example.test/ignored-path"), {
      fetch: (input: Request) => {
        requested.push(input.url);
        return Promise.resolve(Response.json({ status: "ok" }));
      },
    });

    const { data, error } = await client.GET("/health/live");

    expect(error).toBeUndefined();
    expect(data).toEqual({ status: "ok" });
    expect(requested).toEqual(["https://api.example.test/health/live"]);
    expectTypeOf(data).toEqualTypeOf<components["schemas"]["LivenessResponse"] | undefined>();
  });
});
