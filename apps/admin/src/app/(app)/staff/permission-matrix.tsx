import { Checkbox } from "@repo/ui";
import type { ReactNode } from "react";

import type { Schemas } from "@/lib/admin-api";

/** Permissions grouped by area (the part before ":"), as checkboxes named `permissions`. */
export function PermissionMatrix({
  catalog,
  granted,
  grantable,
  disabled = false,
}: {
  readonly catalog: readonly Schemas["PermissionInfo"][];
  readonly granted: ReadonlySet<string>;
  /** What the signed-in admin holds: nobody can grant more than they have. */
  readonly grantable: ReadonlySet<string>;
  readonly disabled?: boolean;
}): ReactNode {
  const areas = new Map<string, Schemas["PermissionInfo"][]>();
  for (const permission of catalog) {
    const area = permission.key.split(":")[0] ?? permission.key;
    areas.set(area, [...(areas.get(area) ?? []), permission]);
  }
  return (
    <div className="grid gap-6 md:grid-cols-2 lg:grid-cols-3">
      {[...areas].map(([area, permissions]) => (
        <fieldset key={area} className="flex flex-col gap-2 border border-border px-4 py-3">
          <legend className="label-caps px-1 text-fg-muted">{area.replaceAll("_", " ")}</legend>
          {permissions.map((permission) => {
            const locked = disabled || !grantable.has(permission.key);
            return (
              <div key={permission.key}>
                <Checkbox
                  label={permission.description}
                  name="permissions"
                  value={permission.key}
                  defaultChecked={granted.has(permission.key)}
                  disabled={locked}
                />
                {/* Disabled boxes are not submitted: keep what is granted as it is. */}
                {locked && granted.has(permission.key) ? (
                  <input type="hidden" name="permissions" value={permission.key} />
                ) : null}
              </div>
            );
          })}
        </fieldset>
      ))}
    </div>
  );
}
