import { isSecure } from "@repo/auth/config";

/** The guest session cookie (bag and customisation work before sign-in): `__Host-` over https. */
export function guestCookieName(appUrl: URL): string {
  return `${isSecure(appUrl) ? "__Host-" : ""}c_guest`;
}
