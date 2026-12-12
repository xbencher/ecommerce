"use server";

import type { FormState } from "@repo/auth/forms";
import { z } from "zod";

import { all, checked, mutate, text } from "@/lib/mutation";

/** Staff and roles as the signed-in admin. The API refuses granting what you do not hold. */

const uuid = z.uuid();
const STAFF = "/staff";
const ROLES = "/staff/roles";
const none = z.object({});

export async function inviteStaff(previous: FormState, form: FormData): Promise<FormState> {
  return mutate(previous, form, {
    schema: z.object({
      email: z.email().max(254),
      full_name: z.string().min(1).max(120),
      role_ids: z.array(uuid).min(1).max(20),
    }),
    read: (f) => ({
      email: text(f, "email").toLowerCase(),
      full_name: text(f, "full_name"),
      role_ids: all(f, "role_ids"),
    }),
    invalid: "Enter their name and email address, and choose at least one role.",
    call: (api, body) => api.POST("/admin/staff", { body }),
    revalidate: [STAFF],
    next: (made) => `${STAFF}/${made.id}`,
  });
}

export async function updateStaff(
  id: string,
  previous: FormState,
  form: FormData,
): Promise<FormState> {
  return mutate(previous, form, {
    schema: z.object({
      full_name: z.string().min(1).max(120),
      role_ids: z.array(uuid).min(1).max(20),
    }),
    read: (f) => ({ full_name: text(f, "full_name"), role_ids: all(f, "role_ids") }),
    invalid: "Enter a name and choose at least one role.",
    call: (api, body) =>
      api.PATCH("/admin/staff/{user_id}", { params: { path: { user_id: uuid.parse(id) } }, body }),
    revalidate: [STAFF, `${STAFF}/${id}`],
  });
}

export async function setStaffActive(
  id: string,
  previous: FormState,
  form: FormData,
): Promise<FormState> {
  const active = checked(form, "active");
  return mutate(previous, form, {
    schema: z.object({ active: z.boolean() }),
    read: () => ({ active }),
    invalid: "",
    call: (api, body) =>
      api.POST("/admin/staff/{user_id}/active", {
        params: { path: { user_id: uuid.parse(id) } },
        body,
      }),
    revalidate: [STAFF, `${STAFF}/${id}`],
    notice: active ? "Reactivated." : "Deactivated and signed out everywhere.",
  });
}

export async function resetStaffAccess(
  id: string,
  previous: FormState,
  form: FormData,
): Promise<FormState> {
  return mutate(previous, form, {
    schema: none,
    read: () => ({}),
    invalid: "",
    call: (api) =>
      api.POST("/admin/staff/{user_id}/reset-access", {
        params: { path: { user_id: uuid.parse(id) } },
      }),
    revalidate: [STAFF, `${STAFF}/${id}`],
    notice: "Access reset. A new invitation is on its way to them.",
  });
}

export async function resendInvitation(
  id: string,
  previous: FormState,
  form: FormData,
): Promise<FormState> {
  return mutate(previous, form, {
    schema: none,
    read: () => ({}),
    invalid: "",
    call: (api) =>
      api.POST("/admin/staff/{user_id}/invitation", {
        params: { path: { user_id: uuid.parse(id) } },
      }),
    revalidate: [`${STAFF}/${id}`],
    notice: "Invitation sent again.",
  });
}

export async function revokeStaffSession(
  id: string,
  sessionId: string,
  previous: FormState,
  form: FormData,
): Promise<FormState> {
  return mutate(previous, form, {
    schema: none,
    read: () => ({}),
    invalid: "",
    call: (api) =>
      api.DELETE("/admin/staff/{user_id}/sessions/{session_id}", {
        params: { path: { user_id: uuid.parse(id), session_id: uuid.parse(sessionId) } },
      }),
    revalidate: [`${STAFF}/${id}`],
    notice: "Signed out of that device.",
  });
}

export async function revokeAllStaffSessions(
  id: string,
  previous: FormState,
  form: FormData,
): Promise<FormState> {
  return mutate(previous, form, {
    schema: none,
    read: () => ({}),
    invalid: "",
    call: (api) =>
      api.DELETE("/admin/staff/{user_id}/sessions", {
        params: { path: { user_id: uuid.parse(id) } },
      }),
    revalidate: [`${STAFF}/${id}`],
    notice: "Signed out everywhere.",
  });
}

// ---------------------------------------------------------------- roles

const permissions = z
  .array(
    z
      .string()
      .regex(/^[a-z_]+(:[a-z_]+)+$/)
      .max(100),
  )
  .max(200);

export async function createRole(previous: FormState, form: FormData): Promise<FormState> {
  return mutate(previous, form, {
    schema: z.object({
      key: z.string().regex(/^[a-z][a-z_]{1,62}[a-z]$/),
      name: z.string().min(2).max(80),
      description: z.string().max(500),
      permissions,
    }),
    read: (f) => ({
      key: text(f, "key"),
      name: text(f, "name"),
      description: text(f, "description"),
      permissions: all(f, "permissions"),
    }),
    invalid:
      "Give the role a name and a key of lowercase letters and underscores, e.g. studio_lead.",
    call: (api, body) => api.POST("/admin/roles", { body }),
    revalidate: [ROLES],
    next: (made) => `${ROLES}/${made.id}`,
  });
}

export async function updateRole(
  id: string,
  previous: FormState,
  form: FormData,
): Promise<FormState> {
  return mutate(previous, form, {
    schema: z.object({
      name: z.string().min(2).max(80),
      description: z.string().max(500),
      permissions: permissions.nullable(),
    }),
    read: (f) => {
      const chosen = all(f, "permissions");
      const loaded = new Set(all(f, "loaded_permissions"));
      // Unchanged permissions are not sent: renaming a role never touches its access.
      const same = chosen.length === loaded.size && chosen.every((key) => loaded.has(key));
      return {
        name: text(f, "name"),
        description: text(f, "description"),
        permissions: same ? null : chosen,
      };
    },
    invalid: "Give the role a name of at least 2 characters.",
    call: (api, body) =>
      api.PATCH("/admin/roles/{role_id}", { params: { path: { role_id: uuid.parse(id) } }, body }),
    revalidate: [ROLES, `${ROLES}/${id}`, STAFF],
  });
}

export async function deleteRole(
  id: string,
  previous: FormState,
  form: FormData,
): Promise<FormState> {
  return mutate(previous, form, {
    schema: none,
    read: () => ({}),
    invalid: "",
    call: (api) =>
      api.DELETE("/admin/roles/{role_id}", { params: { path: { role_id: uuid.parse(id) } } }),
    revalidate: [ROLES],
    redirectTo: ROLES,
  });
}
