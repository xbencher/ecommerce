import { describe, expect, it } from "vitest";

import { guestCookieName } from "./guest-cookie.ts";

describe("guestCookieName", () => {
  it("uses the __Host- prefix over https only", () => {
    expect(guestCookieName(new URL("https://shop.example.com"))).toBe("__Host-c_guest");
    expect(guestCookieName(new URL("http://localhost:3000"))).toBe("c_guest");
  });
});
