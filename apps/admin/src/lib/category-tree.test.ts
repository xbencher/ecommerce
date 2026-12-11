import { describe, expect, it } from "vitest";

import { childrenOf, flattenTree, subtreeIds, type TreeItem } from "./category-tree.ts";

const items: TreeItem[] = [
  { id: "totes", parent_id: "bags", position: 1, name: "Totes" },
  { id: "bags", parent_id: null, position: 0, name: "Bags" },
  { id: "mini", parent_id: "totes", position: 0, name: "Mini" },
  { id: "clutch", parent_id: "bags", position: 0, name: "Clutches" },
  { id: "silk", parent_id: null, position: 1, name: "Silk" },
  { id: "orphan", parent_id: "deleted", position: 2, name: "Orphan" },
];

describe("flattenTree", () => {
  it("lists parents before children, siblings by position", () => {
    expect(flattenTree(items).map((p) => [p.item.id, p.depth])).toEqual([
      ["bags", 0],
      ["clutch", 1],
      ["totes", 1],
      ["mini", 2],
      ["silk", 0],
      ["orphan", 0],
    ]);
  });

  it("builds breadcrumb trails", () => {
    expect(flattenTree(items).find((p) => p.item.id === "mini")?.trail).toBe("Bags › Totes › Mini");
  });
});

describe("subtreeIds", () => {
  it("covers the category and all descendants", () => {
    expect([...subtreeIds(items, "bags")].sort()).toEqual(["bags", "clutch", "mini", "totes"]);
  });
});

describe("childrenOf", () => {
  it("returns ordered direct children", () => {
    expect(childrenOf(items, "bags").map((c) => c.id)).toEqual(["clutch", "totes"]);
  });
});
