import * as React from "react";
import { ChevronLeft, ChevronRight } from "lucide-react";
import { DayPicker } from "react-day-picker";

import { cn } from "@/lib/utils";

const outfit = { fontFamily: "'Outfit', sans-serif" } as const;

function Calendar({
  className,
  classNames,
  ...props
}: React.ComponentProps<typeof DayPicker>) {
  return (
    <DayPicker
      className={cn("p-2", className)}
      style={outfit}
      classNames={{
        months: "flex flex-col gap-3",
        month: "flex flex-col gap-3",
        month_caption: "flex justify-center items-center h-8 relative",
        caption_label: "text-sm font-medium text-white",
        nav: "flex items-center justify-between absolute inset-x-0 top-0 h-8 px-1",
        button_previous:
          "size-7 rounded-sm border border-white/10 flex items-center justify-center text-[oklch(0.75_0.008_80)] hover:text-white hover:border-[oklch(0.72_0.12_75/40%)] transition-colors disabled:opacity-30 disabled:pointer-events-none",
        button_next:
          "size-7 rounded-sm border border-white/10 flex items-center justify-center text-[oklch(0.75_0.008_80)] hover:text-white hover:border-[oklch(0.72_0.12_75/40%)] transition-colors disabled:opacity-30 disabled:pointer-events-none",
        month_grid: "w-full border-collapse mt-2",
        weekdays: "flex",
        weekday:
          "text-[oklch(0.50_0.008_260)] w-9 text-[0.7rem] font-normal uppercase tracking-wide",
        week: "flex w-full mt-1",
        day: "size-9 p-0 text-center text-sm",
        day_button:
          "size-9 rounded-sm text-[oklch(0.80_0.008_80)] hover:bg-white/5 transition-colors flex items-center justify-center",
        selected:
          "[&>button]:bg-[oklch(0.72_0.12_75)] [&>button]:text-[oklch(0.09_0.005_260)] [&>button]:font-semibold [&>button]:hover:bg-[oklch(0.72_0.12_75)]",
        today: "[&>button]:border [&>button]:border-[oklch(0.72_0.12_75/50%)]",
        outside: "[&>button]:text-[oklch(0.35_0.008_260)]",
        disabled: "[&>button]:text-[oklch(0.30_0.008_260)] [&>button]:pointer-events-none",
        hidden: "invisible",
        ...classNames,
      }}
      components={{
        Chevron: ({ orientation, ...rest }) =>
          orientation === "left" ? <ChevronLeft size={14} {...rest} /> : <ChevronRight size={14} {...rest} />,
      }}
      {...props}
    />
  );
}

export { Calendar };
