/**
 * Calendar-only date picker — click to select, no typed input at all.
 * Replaces the native <input type="date">, whose typed-value parsing
 * depends on the browser's OS/locale settings: it silently expects
 * whatever format that locale uses, rejecting anything else as "invalid
 * value" with no indication of what format it wanted. The calendar
 * widget was always the one part of that native control that worked
 * reliably, so this makes it the only way in.
 */
import { useState } from "react";
import { CalendarIcon } from "lucide-react";
import { Calendar } from "@/components/ui/calendar";
import { Popover, PopoverContent, PopoverTrigger } from "@/components/ui/popover";
import { formatDate } from "@/lib/format";
import { cn } from "@/lib/utils";

const outfit = { fontFamily: "'Outfit', sans-serif" } as const;

function toISODate(d: Date): string {
  const y = d.getFullYear();
  const m = String(d.getMonth() + 1).padStart(2, "0");
  const day = String(d.getDate()).padStart(2, "0");
  return `${y}-${m}-${day}`;
}

function fromISODate(iso: string): Date | undefined {
  if (!iso) return undefined;
  const [y, m, d] = iso.split("-").map(Number);
  if (!y || !m || !d) return undefined;
  return new Date(y, m - 1, d);
}

export function DatePicker({
  value,
  onChange,
  min,
  placeholder = "Elige una fecha",
  className,
}: {
  value: string;
  onChange: (value: string) => void;
  min?: string;
  placeholder?: string;
  className?: string;
}) {
  const [open, setOpen] = useState(false);
  const minDate = min ? fromISODate(min) : undefined;

  return (
    <Popover open={open} onOpenChange={setOpen}>
      <PopoverTrigger asChild>
        <button
          type="button"
          className={cn(
            "w-full h-9 flex items-center gap-2 rounded-md border border-input bg-transparent px-3 text-sm text-left transition-colors hover:border-[oklch(0.72_0.12_75/40%)]",
            value ? "text-white" : "text-[oklch(0.50_0.008_260)]",
            className,
          )}
          style={outfit}
        >
          <CalendarIcon size={14} className="text-[oklch(0.72_0.12_75)] shrink-0" />
          {value ? formatDate(value) : placeholder}
        </button>
      </PopoverTrigger>
      <PopoverContent className="w-auto p-0">
        <Calendar
          mode="single"
          selected={fromISODate(value)}
          onSelect={(d) => {
            if (d) {
              onChange(toISODate(d));
              setOpen(false);
            }
          }}
          disabled={minDate ? { before: minDate } : undefined}
          autoFocus
        />
      </PopoverContent>
    </Popover>
  );
}
