/** Category hierarchy helpers for the admin (the API returns a flat, ordered list). */

export interface TreeItem {
  readonly id: string;
  readonly parent_id: string | null;
  readonly position: number;
  readonly name: string;
}

export interface Placed<T extends TreeItem> {
  readonly item: T;
  readonly depth: number;
  /** "Bags › Totes" */
  readonly trail: string;
}

function childrenByParent<T extends TreeItem>(items: readonly T[]): Map<string | null, T[]> {
  const known = new Set(items.map((item) => item.id));
  const map = new Map<string | null, T[]>();
  for (const item of items) {
    // An orphan (parent deleted or hidden) is shown at the top level rather than lost.
    const parent = item.parent_id !== null && known.has(item.parent_id) ? item.parent_id : null;
    map.set(parent, [...(map.get(parent) ?? []), item]);
  }
  for (const siblings of map.values()) {
    siblings.sort((a, b) => a.position - b.position || a.name.localeCompare(b.name));
  }
  return map;
}

/** Depth-first display order: each parent followed by its children. */
export function flattenTree<T extends TreeItem>(items: readonly T[]): Placed<T>[] {
  const children = childrenByParent(items);
  const out: Placed<T>[] = [];
  const visit = (parent: string | null, depth: number, trail: string): void => {
    for (const item of children.get(parent) ?? []) {
      const path = trail === "" ? item.name : `${trail} › ${item.name}`;
      out.push({ item, depth, trail: path });
      visit(item.id, depth + 1, path);
    }
  };
  visit(null, 0, "");
  return out;
}

export function childrenOf<T extends TreeItem>(items: readonly T[], parent: string | null): T[] {
  return childrenByParent(items).get(parent) ?? [];
}

/** The category and everything under it: never valid as its own new parent. */
export function subtreeIds(items: readonly TreeItem[], root: string): Set<string> {
  const children = childrenByParent(items);
  const found = new Set<string>([root]);
  const stack = [root];
  for (let id = stack.pop(); id !== undefined; id = stack.pop()) {
    for (const child of children.get(id) ?? []) {
      if (!found.has(child.id)) {
        found.add(child.id);
        stack.push(child.id);
      }
    }
  }
  return found;
}
