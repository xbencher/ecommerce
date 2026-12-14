import Image from "next/image";
import type { ChangeEvent, ReactNode } from "react";

import { cx } from "../lib/cx.ts";
import type { HexColor } from "../tokens.ts";

interface SwatchBase {
  readonly value: string;
  /** Accessible name, e.g. "Bordeaux" or "Mulberry silk". */
  readonly label: string;
  readonly disabled?: boolean;
}

export interface ColorSwatch extends SwatchBase {
  readonly kind: "color";
  /** Validate admin input with isHexColor() before building options. */
  readonly hex: HexColor;
}

export interface TextureSwatch extends SwatchBase {
  readonly kind: "texture";
  readonly imageSrc: string;
}

export type SwatchOption = ColorSwatch | TextureSwatch;

interface SwatchGroupBase {
  /** Visible group label, e.g. "Colour". */
  readonly legend: string;
  /** Form field name; must be unique within the form. */
  readonly name: string;
  readonly options: readonly SwatchOption[];
  /** Show each swatch's name under it (otherwise names are announced but not shown). */
  readonly showLabels?: boolean;
  readonly className?: string;
}

interface ControlledSwatchGroup extends SwatchGroupBase {
  readonly value: string;
  readonly onValueChange: (value: string) => void;
}

interface UncontrolledSwatchGroup extends SwatchGroupBase {
  readonly defaultValue?: string;
}

export type SwatchGroupProps = ControlledSwatchGroup | UncontrolledSwatchGroup;

function SwatchFace({ option }: { readonly option: SwatchOption }): ReactNode {
  switch (option.kind) {
    case "color":
      // SVG fill instead of an inline style attribute: works under a strict CSP (no style-src-attr).
      return (
        <svg aria-hidden="true" viewBox="0 0 32 32" className="size-8 rounded-full">
          <circle cx="16" cy="16" r="16" fill={option.hex} />
        </svg>
      );
    case "texture":
      return (
        <Image
          src={option.imageSrc}
          alt=""
          width={32}
          height={32}
          sizes="32px"
          className="size-8 rounded-full object-cover"
        />
      );
  }
}

/**
 * Colour/material picker built on native radio inputs: arrow-key navigation, form submission
 * and screen-reader semantics come from the platform. Each target is 44 × 44px.
 */
export function SwatchGroup(props: SwatchGroupProps): ReactNode {
  const { legend, name, options, showLabels = false, className } = props;
  const isControlled = "onValueChange" in props;
  const handleChange = isControlled
    ? (event: ChangeEvent<HTMLInputElement>): void => {
        props.onValueChange(event.target.value);
      }
    : undefined;

  return (
    <fieldset className={cx("flex flex-col gap-3", className)}>
      <legend className="label-caps mb-3 text-fg-muted">{legend}</legend>
      <div className="flex flex-wrap gap-2">
        {options.map((option) => {
          const checkedProps = isControlled
            ? { checked: props.value === option.value, onChange: handleChange }
            : { defaultChecked: props.defaultValue === option.value };
          return (
            <label
              key={option.value}
              className={cx(
                "group flex flex-col items-center gap-1",
                option.disabled === true ? "cursor-not-allowed opacity-50" : "cursor-pointer",
              )}
            >
              <input
                type="radio"
                name={name}
                value={option.value}
                disabled={option.disabled}
                className="peer sr-only"
                {...checkedProps}
              />
              <span className="flex size-11 items-center justify-center rounded-full border border-border-strong transition-shadow duration-fast ease-standard peer-checked:border-fg peer-checked:ring-1 peer-checked:ring-fg peer-focus-visible:outline-2 peer-focus-visible:outline-offset-2 peer-focus-visible:outline-focus">
                <SwatchFace option={option} />
              </span>
              <span
                className={showLabels ? "max-w-20 text-center text-xs text-fg-muted" : "sr-only"}
              >
                {option.label}
              </span>
            </label>
          );
        })}
      </div>
    </fieldset>
  );
}
