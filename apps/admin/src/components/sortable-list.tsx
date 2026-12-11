"use client";

import { CSRF_FIELD, FormAlert, initialFormState } from "@repo/auth/forms";
import { Button, cx } from "@repo/ui";
import {
  startTransition,
  useActionState,
  useEffect,
  useRef,
  useState,
  type DragEvent,
  type ReactNode,
} from "react";

import type { FormAction } from "./action-form.tsx";

export interface SortableItem {
  readonly id: string;
  /** Plain-text name, used in announcements and button labels. */
  readonly label: string;
  readonly content: ReactNode;
}

export interface SortableListProps {
  readonly items: readonly SortableItem[];
  /** Receives every id, in the new order, as repeated `ids` fields. */
  readonly action: FormAction;
  readonly csrf: string;
  /** Accessible name of the list, e.g. "Images". */
  readonly label: string;
  readonly hiddenFields?: Readonly<Record<string, string>>;
}

function moved<T>(list: readonly T[], from: number, to: number): T[] {
  const next = [...list];
  const [item] = next.splice(from, 1);
  if (item !== undefined) next.splice(to, 0, item);
  return next;
}

/**
 * Reorderable list: drag with a pointer, or use the Move up / Move down buttons from the
 * keyboard. Each move is announced; nothing is saved until "Save order".
 */
export function SortableList({
  items,
  action,
  csrf,
  label,
  hiddenFields = {},
}: SortableListProps): ReactNode {
  const [order, setOrder] = useState<readonly SortableItem[]>(items);
  const [dragging, setDragging] = useState<number | null>(null);
  const [announcement, setAnnouncement] = useState("");
  const [state, formAction, pending] = useActionState(action, initialFormState);
  const [savedOrder, setSavedOrder] = useState(items.map((item) => item.id).join());
  const submitted = useRef(savedOrder);

  // Only a confirmed save makes the order clean again.
  useEffect(() => {
    if (state.notice !== undefined) setSavedOrder(submitted.current);
  }, [state]);

  const currentOrder = order.map((item) => item.id).join();
  const dirty = currentOrder !== savedOrder;

  function move(from: number, to: number): void {
    if (to < 0 || to >= order.length || from === to) return;
    const item = order[from];
    setOrder(moved(order, from, to));
    if (item !== undefined) {
      setAnnouncement(
        `${item.label} moved to position ${String(to + 1)} of ${String(order.length)}.`,
      );
    }
  }

  function onDrop(event: DragEvent<HTMLButtonElement>, to: number): void {
    event.preventDefault();
    if (dragging !== null) move(dragging, to);
    setDragging(null);
  }

  function save(): void {
    const form = new FormData();
    for (const [name, value] of Object.entries(hiddenFields)) form.set(name, value);
    for (const item of order) form.append("ids", item.id);
    form.set(CSRF_FIELD, csrf);
    submitted.current = currentOrder;
    startTransition(() => {
      formAction(form);
    });
  }

  if (order.length === 0) return null;
  return (
    <div className="flex flex-col gap-4">
      <FormAlert state={state} />
      <ol
        aria-label={label}
        className="flex flex-col divide-y divide-border border-y border-border"
      >
        {order.map((item, index) => (
          <li
            key={item.id}
            className={cx(
              "flex flex-wrap items-center gap-4 py-3",
              dragging === index && "opacity-50",
            )}
          >
            {/*
              Pointer-only drag handle and drop target, spanning the row. Kept out of the tab
              order and the accessibility tree: keyboard and screen-reader users have the Move
              buttons, which do the same thing and are announced.
            */}
            <button
              type="button"
              draggable
              tabIndex={-1}
              aria-hidden="true"
              onDragStart={() => {
                setDragging(index);
              }}
              onDragOver={(event) => {
                event.preventDefault();
              }}
              onDrop={(event) => {
                onDrop(event, index);
              }}
              onDragEnd={() => {
                setDragging(null);
              }}
              className="flex min-w-0 flex-1 cursor-grab items-center gap-4 text-left"
            >
              <span className="select-none text-fg-muted">⠿</span>
              <span className="min-w-0 flex-1">{item.content}</span>
            </button>
            <span className="sr-only">{item.label}</span>
            <div className="flex gap-2">
              <Button
                variant="ghost"
                aria-label={`Move ${item.label} up`}
                disabled={index === 0}
                onClick={() => {
                  move(index, index - 1);
                }}
              >
                ↑
              </Button>
              <Button
                variant="ghost"
                aria-label={`Move ${item.label} down`}
                disabled={index === order.length - 1}
                onClick={() => {
                  move(index, index + 1);
                }}
              >
                ↓
              </Button>
            </div>
          </li>
        ))}
      </ol>
      <p aria-live="polite" className="sr-only">
        {announcement}
      </p>
      {dirty ? (
        <div>
          <Button onClick={save} loading={pending}>
            Save order
          </Button>
        </div>
      ) : null}
    </div>
  );
}
