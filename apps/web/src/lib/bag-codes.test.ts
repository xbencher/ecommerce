import { describe, expect, it } from "vitest";

import { couponCode, giftCardCode } from "./bag-codes.ts";

describe("bag codes", () => {
  it("reads a gift card however it is grouped", () => {
    expect(giftCardCode.parse("7k3m-q9px 2hdr-w4nt")).toBe("7K3MQ9PX2HDRW4NT");
    expect(giftCardCode.parse("7K3MQ9PX2HDRW4NT")).toBe("7K3MQ9PX2HDRW4NT");
  });

  it("does not take short codes or symbols for gift cards", () => {
    expect(giftCardCode.safeParse("WELCOME10").success).toBe(false);
    expect(giftCardCode.safeParse("7K3M-Q9PX-2HDR-W4N!").success).toBe(false);
  });

  it("keeps offer codes to their own shape", () => {
    expect(couponCode.parse(" WELCOME10 ")).toBe("WELCOME10");
    expect(couponCode.safeParse("7K3M-Q9PX 2HDR-W4NT").success).toBe(false);
    expect(couponCode.safeParse("ab").success).toBe(false);
  });
});
