"use client";

import { useEffect } from "react";

const SELECTOR = "[data-reveal]:not([data-revealed])";
const STAGGER_MS = 80;
const MAX_STAGGER_STEPS = 6;

/** Delay a reveal by its position among revealing siblings inside [data-reveal-stagger]. */
function applyStagger(element: HTMLElement): void {
  const group = element.parentElement?.closest("[data-reveal-stagger]");
  if (group === null || group === undefined) return;
  const siblings = [...group.querySelectorAll<HTMLElement>("[data-reveal]")];
  const step = Math.min(siblings.indexOf(element), MAX_STAGGER_STEPS);
  if (step <= 0) return;
  const delay = `${String(step * STAGGER_MS)}ms`;
  element.style.transitionDelay = delay;
  for (const child of element.children) {
    if (child instanceof HTMLElement) child.style.transitionDelay = delay;
  }
}

/**
 * Marks [data-reveal] elements with data-revealed as they scroll into view; the styles live in
 * @repo/ui. Without JavaScript, or under reduced motion, content is simply shown.
 */
export function ScrollReveal(): null {
  useEffect(() => {
    const root = document.documentElement;
    const reveal = (element: Element): void => {
      element.setAttribute("data-revealed", "");
    };

    if (!("IntersectionObserver" in window)) {
      for (const element of document.querySelectorAll(SELECTOR)) reveal(element);
      root.setAttribute("data-reveal-ready", "");
      return undefined;
    }

    const io = new IntersectionObserver(
      (entries) => {
        for (const entry of entries) {
          if (!entry.isIntersecting) continue;
          reveal(entry.target);
          io.unobserve(entry.target);
        }
      },
      { rootMargin: "0px 0px -8% 0px", threshold: 0.12 },
    );

    const watch = (element: Element): void => {
      if (element instanceof HTMLElement) applyStagger(element);
      io.observe(element);
    };
    const scan = (node: Element | Document): void => {
      if (node instanceof Element && node.matches(SELECTOR)) watch(node);
      for (const element of node.querySelectorAll(SELECTOR)) watch(element);
    };

    scan(document);
    root.setAttribute("data-reveal-ready", "");

    // Streamed Suspense content and client navigations add sections after the first scan.
    const mo = new MutationObserver((records) => {
      for (const record of records) {
        for (const node of record.addedNodes) {
          if (node instanceof Element) scan(node);
        }
      }
    });
    mo.observe(document.body, { childList: true, subtree: true });

    return () => {
      io.disconnect();
      mo.disconnect();
    };
  }, []);

  return null;
}
