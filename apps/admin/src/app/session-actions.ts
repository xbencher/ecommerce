"use server";

import {
  accessToken,
  endSession,
  field,
  reach,
  requestContext,
  serverApi,
  verifyCsrf,
} from "@repo/auth";
import { revalidatePath } from "next/cache";
import { redirect } from "next/navigation";
import { z } from "zod";

import { authConfig } from "@/lib/auth";

export async function signOut(form: FormData): Promise<void> {
  if (await verifyCsrf(authConfig, form)) await endSession(authConfig);
  redirect("/login");
}

/** Sign out one of my other devices. */
export async function revokeSession(form: FormData): Promise<void> {
  const id = z.uuid().safeParse(field(form, "session_id"));
  const token = await accessToken(authConfig);
  if (!(await verifyCsrf(authConfig, form)) || !id.success || token === undefined) return;
  await reach(
    serverApi(authConfig, await requestContext(), token).DELETE(
      "/admin/auth/sessions/{session_id}",
      { params: { path: { session_id: id.data } } },
    ),
  );
  revalidatePath("/account");
}
