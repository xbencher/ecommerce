/** Reads `#token=…` from an emailed account link (fragments never reach any server). */

const TOKEN = /^[A-Za-z0-9_-]{43}$/;

/**
 * `undefined` while the page is rendered on the server and hydrated: the fragment is not known
 * yet, which is different from an address without a usable token (`null`).
 */
export type FragmentToken = string | null | undefined;

export function notReadYet(): undefined {
  return undefined;
}

export function fragmentToken(): string | null {
  const value = new URLSearchParams(window.location.hash.slice(1)).get("token");
  return value !== null && TOKEN.test(value) ? value : null;
}

export function subscribeToHash(onChange: () => void): () => void {
  window.addEventListener("hashchange", onChange);
  return () => {
    window.removeEventListener("hashchange", onChange);
  };
}
