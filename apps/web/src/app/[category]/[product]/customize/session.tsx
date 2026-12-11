"use client";

import type { components } from "@repo/api-client";
import { createContext, useContext, useEffect, useMemo, useState, type ReactNode } from "react";

/**
 * Per-visitor data for the customizer (CSRF token, sign-in state, a saved design to reopen).
 * The page shell is static and cached; this arrives from a small streamed Suspense child, so
 * the expensive part of the page is never rendered per request.
 */

export interface SavedDesign {
  readonly id: string;
  readonly name: string | null;
  readonly variantId: string | null;
  readonly spec: components["schemas"]["DesignSpec"];
  readonly images: readonly components["schemas"]["DesignImage"][];
  readonly shareToken: string | null;
}

export interface SessionInfo {
  readonly csrf: string;
  readonly signedIn: boolean;
  readonly saved: SavedDesign | null;
}

interface SessionStore {
  readonly info: SessionInfo | null;
  readonly set: (info: SessionInfo) => void;
}

const SessionContext = createContext<SessionStore>({ info: null, set: () => undefined });

export function SessionProvider({ children }: { readonly children: ReactNode }): ReactNode {
  const [info, set] = useState<SessionInfo | null>(null);
  const store = useMemo(() => ({ info, set }), [info]);
  return <SessionContext value={store}>{children}</SessionContext>;
}

/** Rendered by the streamed server part; hands its props to the customizer. */
export function SessionFeed({ csrf, signedIn, saved }: SessionInfo): null {
  const { set } = useContext(SessionContext);
  useEffect(() => {
    set({ csrf, signedIn, saved });
  }, [set, csrf, signedIn, saved]);
  return null;
}

export function useSession(): SessionInfo | null {
  return useContext(SessionContext).info;
}
