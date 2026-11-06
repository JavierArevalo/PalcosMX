/**
 * Small confirmation dialog for irreversible actions (cancelling a booking,
 * claiming a deposit). Keeps the shadcn Dialog look used everywhere else.
 */
import type { ReactNode } from "react";
import { Button } from "@/components/ui/button";
import {
  Dialog,
  DialogContent,
  DialogDescription,
  DialogFooter,
  DialogHeader,
  DialogTitle,
} from "@/components/ui/dialog";

const outfit = { fontFamily: "'Outfit', sans-serif" } as const;

export default function ConfirmDialog({
  open,
  onOpenChange,
  title,
  description,
  children,
  confirmLabel,
  busyLabel = "Un momento...",
  busy = false,
  destructive = true,
  onConfirm,
}: {
  open: boolean;
  onOpenChange: (open: boolean) => void;
  title: string;
  description: ReactNode;
  children?: ReactNode;
  confirmLabel: string;
  busyLabel?: string;
  busy?: boolean;
  destructive?: boolean;
  onConfirm: () => void;
}) {
  return (
    <Dialog open={open} onOpenChange={onOpenChange}>
      <DialogContent className="bg-[oklch(0.13_0.007_260)] border-white/10">
        <DialogHeader>
          <DialogTitle style={{ fontFamily: "'Cormorant Garamond', serif" }} className="text-2xl">
            {title}
          </DialogTitle>
          <DialogDescription style={outfit}>{description}</DialogDescription>
        </DialogHeader>
        {children}
        <DialogFooter>
          <Button variant="ghost" onClick={() => onOpenChange(false)} style={outfit}>
            Volver
          </Button>
          <Button
            onClick={onConfirm}
            disabled={busy}
            variant={destructive ? "destructive" : "default"}
            className={destructive ? "rounded-sm" : "btn-gold rounded-sm"}
          >
            {busy ? busyLabel : confirmLabel}
          </Button>
        </DialogFooter>
      </DialogContent>
    </Dialog>
  );
}
