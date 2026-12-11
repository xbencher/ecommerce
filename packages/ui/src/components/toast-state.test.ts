import { describe, expect, it } from "vitest";

import {
  createToast,
  DEFAULT_TOAST_DURATION_MS,
  MAX_VISIBLE_TOASTS,
  MIN_TOAST_DURATION_MS,
  toastReducer,
  type Toast,
} from "./toast-state.ts";

describe("createToast", () => {
  it("defaults to a neutral toast that auto-dismisses", () => {
    expect(createToast({ title: "Added to bag" }, "t1")).toEqual({
      id: "t1",
      title: "Added to bag",
      description: null,
      tone: "neutral",
      durationMs: DEFAULT_TOAST_DURATION_MS,
    });
  });

  it("keeps errors on screen until dismissed", () => {
    expect(createToast({ title: "Payment failed", tone: "error" }, "t1").durationMs).toBeNull();
  });

  it("never auto-dismisses faster than people can read", () => {
    expect(createToast({ title: "Saved", durationMs: 500 }, "t1").durationMs).toBe(
      MIN_TOAST_DURATION_MS,
    );
  });
});

describe("toastReducer", () => {
  const toast = (id: string): Toast => createToast({ title: id }, id);

  it("adds and dismisses", () => {
    const added = toastReducer([], { type: "add", toast: toast("a") });
    expect(added.map((t) => t.id)).toEqual(["a"]);
    expect(toastReducer(added, { type: "dismiss", id: "a" })).toEqual([]);
  });

  it(`keeps only the newest ${String(MAX_VISIBLE_TOASTS)} toasts`, () => {
    let state: readonly Toast[] = [];
    for (const id of ["a", "b", "c", "d"]) {
      state = toastReducer(state, { type: "add", toast: toast(id) });
    }
    expect(state.map((t) => t.id)).toEqual(["b", "c", "d"]);
  });

  it("ignores unknown ids", () => {
    const state = [toast("a")];
    expect(toastReducer(state, { type: "dismiss", id: "zzz" })).toEqual(state);
  });
});
