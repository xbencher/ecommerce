"use client";

import { Button, SwatchGroup, type ThemeName } from "@repo/ui";
import { Dialog, Drawer } from "@repo/ui/modal";
import { useToast } from "@repo/ui/toast";
import { palette } from "@repo/ui/tokens";
import { useState, type ReactNode } from "react";

/**
 * Client island for the styleguide. Dialogs render in the top layer but stay in the DOM tree,
 * so they inherit the surrounding [data-theme] tokens.
 */
export function InteractiveDemos({ theme }: { readonly theme: ThemeName }): ReactNode {
  const [dialogOpen, setDialogOpen] = useState(false);
  const [drawerOpen, setDrawerOpen] = useState(false);
  const [colour, setColour] = useState("onyx");
  const toast = useToast();

  return (
    <div className="flex flex-col gap-6">
      <div className="flex flex-wrap gap-4">
        <Button
          variant="secondary"
          onClick={() => {
            setDialogOpen(true);
          }}
        >
          Open dialog
        </Button>
        <Button
          variant="secondary"
          onClick={() => {
            setDrawerOpen(true);
          }}
        >
          Open drawer
        </Button>
        <Button
          variant="ghost"
          onClick={() => {
            toast.show({
              title: "Added to your bag",
              description: "Silk Paisley Noir · 90 × 90 cm",
            });
          }}
        >
          Show toast
        </Button>
        <Button
          variant="ghost"
          onClick={() => {
            toast.show({
              title: "Payment declined",
              description: "Your card was not charged.",
              tone: "error",
            });
          }}
        >
          Show error toast
        </Button>
      </div>

      <SwatchGroup
        legend={`Controlled swatch — selected: ${colour}`}
        name={`controlled-${theme}`}
        value={colour}
        onValueChange={setColour}
        options={[
          { kind: "color", value: "onyx", label: "Onyx", hex: palette.onyx },
          { kind: "color", value: "bordeaux", label: "Bordeaux", hex: palette.bordeaux },
          { kind: "color", value: "champagne", label: "Champagne", hex: palette.champagne },
        ]}
      />

      <Dialog
        open={dialogOpen}
        onClose={() => {
          setDialogOpen(false);
        }}
        title="Remove this design?"
        description="Your saved design will be deleted. This cannot be undone."
        footer={
          <>
            <Button
              variant="ghost"
              onClick={() => {
                setDialogOpen(false);
              }}
            >
              Keep it
            </Button>
            <Button
              onClick={() => {
                setDialogOpen(false);
                toast.show({ title: "Design removed", tone: "success" });
              }}
            >
              Remove
            </Button>
          </>
        }
      />
      <Drawer
        open={drawerOpen}
        onClose={() => {
          setDrawerOpen(false);
        }}
        title="Your bag"
        footer={
          <Button
            fullWidth
            onClick={() => {
              setDrawerOpen(false);
            }}
          >
            Continue shopping
          </Button>
        }
      >
        <p className="text-fg-muted">Your bag is empty.</p>
      </Drawer>
    </div>
  );
}
