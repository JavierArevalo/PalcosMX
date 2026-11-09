/**
 * Guided browsing for /explorar: pick a stadium, then a date with
 * availability there, then the suites free on that date. Testers found the
 * flat grid hard to scan once several palcos and dates mix; this keeps each
 * step to one decision. Works client-side on the full availability feed,
 * which is small at this stage.
 */
import { useMemo } from "react";
import { motion } from "framer-motion";
import { ChevronRight, MapPin, CalendarDays, Armchair } from "lucide-react";
import type { FeedEntry, Stadium } from "@/lib/api";
import { formatDate, formatMXN } from "@/lib/format";
import { stadiumImage } from "@/lib/images";
import ListingCard from "@/components/listings/ListingCard";
import { ListingGridSkeleton } from "@/components/FeaturedVenues";

const serif = { fontFamily: "'Cormorant Garamond', serif" } as const;
const outfit = { fontFamily: "'Outfit', sans-serif" } as const;

export interface GuidedSelection {
  stadiumId: string | null;
  date: string | null;
}

export default function GuidedBrowse({
  entries,
  stadiums,
  isLoading,
  selection,
  onChange,
  onRequest,
}: {
  entries: FeedEntry[];
  stadiums: Stadium[];
  isLoading: boolean;
  selection: GuidedSelection;
  onChange: (next: GuidedSelection) => void;
  onRequest: (entry: FeedEntry) => void;
}) {
  // Stadiums that actually have something to rent, with their counts.
  const stadiumRows = useMemo(() => {
    const byStadium = new Map<string, FeedEntry[]>();
    for (const e of entries) byStadium.set(e.stadium_id, [...(byStadium.get(e.stadium_id) ?? []), e]);
    return stadiums
      .filter((s) => byStadium.has(s.id))
      .map((s) => {
        const list = byStadium.get(s.id)!;
        return {
          stadium: s,
          dates: new Set(list.map((e) => e.date)).size,
          suites: new Set(list.map((e) => e.box_id)).size,
          from: Math.min(...list.map((e) => e.price)),
          next: list.map((e) => e.date).sort()[0],
        };
      })
      .sort((a, b) => a.next.localeCompare(b.next));
  }, [entries, stadiums]);

  const stadium = stadiums.find((s) => s.id === selection.stadiumId) ?? null;
  const inStadium = useMemo(() => entries.filter((e) => e.stadium_id === selection.stadiumId), [entries, selection.stadiumId]);
  const dateRows = useMemo(() => {
    const byDate = new Map<string, FeedEntry[]>();
    for (const e of inStadium) byDate.set(e.date, [...(byDate.get(e.date) ?? []), e]);
    return Array.from(byDate.entries())
      .sort(([a], [b]) => a.localeCompare(b))
      .map(([date, list]: [string, FeedEntry[]]) => ({
        date,
        event: list.map((e) => e.description).find(Boolean) ?? "",
        suites: list.length,
        from: Math.min(...list.map((e) => e.price)),
      }));
  }, [inStadium]);
  const onDate = useMemo(
    () => inStadium.filter((e) => e.date === selection.date).sort((a, b) => a.price - b.price),
    [inStadium, selection.date],
  );

  if (isLoading) return <ListingGridSkeleton />;

  const crumb = (label: string, onClick?: () => void) =>
    onClick ? (
      <button onClick={onClick} className="text-[oklch(0.72_0.12_75)] hover:text-white transition-colors" style={outfit}>
        {label}
      </button>
    ) : (
      <span className="text-white" style={outfit}>{label}</span>
    );

  return (
    <div className="space-y-8">
      {/* Breadcrumb */}
      <div className="flex flex-wrap items-center gap-2 text-sm">
        {crumb("Estadios", selection.stadiumId ? () => onChange({ stadiumId: null, date: null }) : undefined)}
        {stadium && (
          <>
            <ChevronRight size={14} className="text-[oklch(0.50_0.008_260)]" />
            {crumb(stadium.name, selection.date ? () => onChange({ stadiumId: stadium.id, date: null }) : undefined)}
          </>
        )}
        {selection.date && (
          <>
            <ChevronRight size={14} className="text-[oklch(0.50_0.008_260)]" />
            {crumb(formatDate(selection.date))}
          </>
        )}
      </div>

      {/* Step 1: stadiums */}
      {!selection.stadiumId && (
        stadiumRows.length === 0 ? (
          <p className="text-center text-[oklch(0.58_0.010_260)] italic py-16" style={outfit}>
            Por ahora no hay palcos publicados. Vuelve pronto.
          </p>
        ) : (
          <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-3 gap-6">
            {stadiumRows.map((row, i) => (
              <motion.button
                key={row.stadium.id}
                initial={{ opacity: 0, y: 20 }}
                animate={{ opacity: 1, y: 0 }}
                transition={{ duration: 0.4, delay: i * 0.05 }}
                onClick={() => onChange({ stadiumId: row.stadium.id, date: null })}
                className="group text-left bg-[oklch(0.13_0.007_260)] rounded-lg overflow-hidden border border-white/6 hover:border-[oklch(0.72_0.12_75/40%)] transition-all hover:-translate-y-1"
              >
                <div className="relative h-40 overflow-hidden">
                  <img src={stadiumImage(row.stadium.name)} alt={row.stadium.name} className="w-full h-full object-cover group-hover:scale-105 transition-transform duration-700" />
                  <div className="absolute inset-0 bg-gradient-to-t from-[oklch(0.09_0.005_260)] to-transparent" />
                </div>
                <div className="p-5">
                  <h3 className="text-xl font-semibold text-white" style={serif}>{row.stadium.name}</h3>
                  <p className="flex items-center gap-1 text-xs text-[oklch(0.58_0.010_260)] mt-1" style={outfit}>
                    <MapPin size={11} className="text-[oklch(0.72_0.12_75)]" /> {row.stadium.city}
                  </p>
                  <div className="flex flex-wrap gap-x-4 gap-y-1 mt-3 text-xs text-[oklch(0.75_0.008_80)]" style={outfit}>
                    <span className="flex items-center gap-1"><CalendarDays size={12} /> {row.dates} {row.dates === 1 ? "fecha" : "fechas"}</span>
                    <span className="flex items-center gap-1"><Armchair size={12} /> {row.suites} {row.suites === 1 ? "palco" : "palcos"}</span>
                    <span>desde <span className="text-gold-gradient font-semibold">{formatMXN(row.from)}</span></span>
                  </div>
                </div>
              </motion.button>
            ))}
          </div>
        )
      )}

      {/* Step 2: dates in the stadium */}
      {selection.stadiumId && !selection.date && (
        <div className="space-y-3 max-w-3xl">
          <p className="text-sm text-[oklch(0.58_0.010_260)]" style={outfit}>
            Elige la fecha del evento. Mostramos solo los días con palcos disponibles.
          </p>
          {dateRows.map((row, i) => (
            <motion.button
              key={row.date}
              initial={{ opacity: 0, x: -10 }}
              animate={{ opacity: 1, x: 0 }}
              transition={{ duration: 0.3, delay: i * 0.04 }}
              onClick={() => onChange({ stadiumId: selection.stadiumId, date: row.date })}
              className="w-full flex flex-wrap items-center justify-between gap-3 text-left bg-[oklch(0.13_0.007_260)] border border-white/6 hover:border-[oklch(0.72_0.12_75/40%)] rounded-lg px-5 py-4 transition-colors"
            >
              <div>
                <div className="text-lg font-semibold text-white" style={serif}>{formatDate(row.date)}</div>
                <div className="text-xs text-[oklch(0.58_0.010_260)]" style={outfit}>{row.event || "Evento por confirmar"}</div>
              </div>
              <div className="flex items-center gap-4 text-xs text-[oklch(0.75_0.008_80)]" style={outfit}>
                <span>{row.suites} {row.suites === 1 ? "palco" : "palcos"}</span>
                <span>desde <span className="text-gold-gradient font-semibold">{formatMXN(row.from)}</span></span>
                <ChevronRight size={16} className="text-[oklch(0.72_0.12_75)]" />
              </div>
            </motion.button>
          ))}
        </div>
      )}

      {/* Step 3: suites on that date */}
      {selection.stadiumId && selection.date && (
        <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-3 gap-6">
          {onDate.map((entry, i) => (
            <ListingCard key={entry.listing_id} entry={entry} index={i} actionLabel="Solicitar" onAction={() => onRequest(entry)} />
          ))}
        </div>
      )}
    </div>
  );
}
