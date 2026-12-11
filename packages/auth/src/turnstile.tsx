"use client";

import Script from "next/script";
import { useEffect, useRef, useState, type ReactNode } from "react";

interface TurnstileRenderOptions {
  readonly sitekey: string;
  readonly action: string;
  readonly theme: "light" | "dark" | "auto";
  readonly appearance: "always" | "execute" | "interaction-only";
}

interface TurnstileApi {
  render(container: HTMLElement, options: TurnstileRenderOptions): string | undefined;
  reset(widgetId: string): void;
  remove(widgetId: string): void;
}

declare global {
  interface Window {
    turnstile?: TurnstileApi;
  }
}

const SCRIPT_URL = "https://challenges.cloudflare.com/turnstile/v0/api.js?render=explicit";

export interface TurnstileProps {
  readonly siteKey: string;
  /** Must match the action the API verifies (e.g. `customer-login`). */
  readonly action: string;
  /** Change after every submission: tokens are single-use, so the widget re-issues one. */
  readonly resetKey: number;
}

/**
 * Cloudflare Turnstile, rendered explicitly into the enclosing form. The widget adds a hidden
 * `cf-turnstile-response` field, which the Server Action forwards to the API for validation.
 * Most visitors never see a challenge ("interaction-only").
 */
export function Turnstile({ siteKey, action, resetKey }: TurnstileProps): ReactNode {
  const container = useRef<HTMLDivElement>(null);
  const widgetId = useRef<string | undefined>(undefined);
  const [ready, setReady] = useState(false);

  useEffect(() => {
    const api = window.turnstile;
    const element = container.current;
    if (!ready || api === undefined || element === null) return;
    widgetId.current = api.render(element, {
      sitekey: siteKey,
      action,
      theme: "auto",
      appearance: "interaction-only",
    });
    return () => {
      if (widgetId.current !== undefined) api.remove(widgetId.current);
      widgetId.current = undefined;
    };
  }, [ready, siteKey, action]);

  useEffect(() => {
    if (resetKey > 0 && widgetId.current !== undefined) window.turnstile?.reset(widgetId.current);
  }, [resetKey]);

  return (
    <>
      <Script
        src={SCRIPT_URL}
        strategy="afterInteractive"
        onReady={() => {
          setReady(true);
        }}
      />
      <div ref={container} />
    </>
  );
}
