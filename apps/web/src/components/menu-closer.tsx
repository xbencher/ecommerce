"use client";

import { useEffect } from "react";

/**
 * Closes the header's menus once a link in them is chosen. The header stays mounted across
 * client-side navigation, so the open <details>, and the hover and focus that hold the Products
 * menu open, would otherwise outlive the page they were opened on.
 *
 * `data-closed` overrides the hover until the pointer leaves the menu or its button is used again.
 */
export function MenuCloser(): null {
  useEffect(() => {
    function onClick(event: MouseEvent): void {
      if (!(event.target instanceof Element)) return;
      const menu = event.target.closest("[data-menu]");
      if (!(menu instanceof HTMLElement)) return;
      if (event.target.closest("a") === null) {
        menu.removeAttribute("data-closed");
        return;
      }
      if (menu instanceof HTMLDetailsElement) {
        menu.open = false;
        return;
      }
      if (document.activeElement instanceof HTMLElement) document.activeElement.blur();
      menu.setAttribute("data-closed", "");
      const reopen = (): void => {
        menu.removeAttribute("data-closed");
        menu.removeEventListener("mouseleave", reopen);
        menu.removeEventListener("focusin", reopen);
      };
      menu.addEventListener("mouseleave", reopen);
      menu.addEventListener("focusin", reopen);
    }
    document.addEventListener("click", onClick);
    return () => {
      document.removeEventListener("click", onClick);
    };
  }, []);
  return null;
}
