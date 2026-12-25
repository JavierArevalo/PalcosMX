/**
 * Owner: one private box — its listings (publish / remove) in the
 * FeaturedVenues visual language.
 */
import { useState } from "react";
import { useQuery, useQueryClient } from "@tanstack/react-query";
import { toast } from "sonner";
import { CalendarPlus, Trash2, MapPin, Users, Lock, Link as LinkIcon } from "lucide-react";
import { api, post, del, type Box, type Stadium, type BoxListing, type StadiumEvent } from "@/lib/api";
import { formatMXN, formatDate } from "@/lib/format";
import { Input } from "@/components/ui/input";
import { Button } from "@/components/ui/button";
import { Checkbox } from "@/components/ui/checkbox";
import { DatePicker } from "@/components/ui/date-picker";

function copyPrivateLink(listingId: string) {
  const url = `${window.location.origin}/palco/${listingId}`;
  navigator.clipboard.writeText(url)
    .then(() => toast.success("Enlace copiado — compártelo con tu arrendatario."))
    .catch(() => toast.error("No se pudo copiar el enlace"));
}

const outfit = { fontFamily: "'Outfit', sans-serif" } as const;
const serif = { fontFamily: "'Cormorant Garamond', serif" } as const;

function ListingForm({ box, onDone }: { box: Box; onDone: () => void }) {
  const [date, setDate] = useState("");
  const [price, setPrice] = useState("");
  const [description, setDescription] = useState("");
  const [isPrivate, setIsPrivate] = useState(false);
  const [busy, setBusy] = useState(false);
  const { data: stadiumEvents } = useQuery({
    queryKey: ["stadiumEvents", box.stadium_id],
    queryFn: () => api<StadiumEvent[]>(`/api/stadiums/${box.stadium_id}/events`),
  });
  const knownEvent = stadiumEvents?.find((e) => e.date === date)?.event;

  const publish = async () => {
    if (!date || !price) {
      toast.error("La fecha y el precio son obligatorios");
      return;
    }
    setBusy(true);
    try {
      const created = await post<BoxListing>(`/api/boxes/${box.id}/listings`, {
        date,
        price: Number(price),
        description: description.trim(),
        is_private: isPrivate,
      });
      toast.success("Publicación creada.");
      if (isPrivate) copyPrivateLink(created.listing_id);
      setDate("");
      setPrice("");
      setDescription("");
      setIsPrivate(false);
      onDone();
    } catch (e) {
      toast.error(e instanceof Error ? e.message : "No se pudo publicar");
    } finally {
      setBusy(false);
    }
  };

  return (
    <div className="border border-white/8 rounded-md p-3 space-y-2 bg-white/[0.02]">
      <div className="grid grid-cols-2 gap-2">
        <DatePicker value={date} onChange={setDate} min={new Date().toISOString().slice(0, 10)} className="h-8 text-xs" />
        <Input type="number" min="0" step="0.01" placeholder="Precio (MXN)" value={price} onChange={(e) => setPrice(e.target.value)} className="text-xs" />
      </div>
      <Input placeholder={knownEvent ? knownEvent : "Evento (p. ej. Clásico Regiomontano)"} value={description || (knownEvent && !description ? "" : description)} onChange={(e) => setDescription(e.target.value)} className="text-xs" />
      {knownEvent && !description && (
        <p className="text-[11px] text-[oklch(0.72_0.12_75)]" style={outfit}>Ese día hay: {knownEvent}. Se usará si no escribes otro evento.</p>
      )}
      <label className="flex items-center gap-2 text-xs text-[oklch(0.65_0.010_260)] cursor-pointer" style={outfit}>
        <Checkbox checked={isPrivate} onCheckedChange={(checked) => setIsPrivate(checked === true)} />
        Privada — solo visible por enlace directo, no aparece en Explorar
      </label>
      <Button onClick={publish} disabled={busy} size="sm" className="btn-gold rounded-sm w-full">
        <CalendarPlus size={13} /> {busy ? "Publicando..." : "Publicar fecha"}
      </Button>
    </div>
  );
}

export default function BoxCard({ box, stadium }: { box: Box; stadium?: Stadium }) {
  const queryClient = useQueryClient();

  const refresh = () => {
    queryClient.invalidateQueries({ queryKey: ["myBoxes"] });
    queryClient.invalidateQueries({ queryKey: ["feed"] });
  };

  const removeListing = async (date: string) => {
    try {
      await del(`/api/boxes/${box.id}/listings/${date}`);
      toast.success("Publicación eliminada.");
      refresh();
    } catch (e) {
      toast.error(e instanceof Error ? e.message : "No se pudo eliminar");
    }
  };

  return (
    <div className="bg-[oklch(0.13_0.007_260)] border border-white/6 rounded-lg p-5 flex flex-col gap-4">
      <div>
        <div className="w-8 h-0.5 bg-gradient-to-r from-[oklch(0.72_0.12_75)] to-transparent mb-3" />
        <h3 className="text-lg font-semibold text-white leading-snug" style={serif}>
          {box.description || "Suite Privada"}
        </h3>
        <div className="flex flex-wrap items-center gap-x-4 gap-y-1 mt-1 text-xs text-[oklch(0.58_0.010_260)]" style={outfit}>
          <span className="flex items-center gap-1">
            <MapPin size={11} className="text-[oklch(0.72_0.12_75)]" />
            {stadium ? `${stadium.name} — ${stadium.city}` : box.stadium_id}
            {box.location_in_stadium ? ` · ${box.location_in_stadium}` : ""}
          </span>
          <span className="flex items-center gap-1">
            <Users size={11} /> {box.capacity} personas
          </span>
        </div>
      </div>

      {/* Listings */}
      <div className="space-y-2">
        {box.available_dates.length === 0 ? (
          <p className="text-xs text-[oklch(0.50_0.008_260)] italic" style={outfit}>
            Sin fechas publicadas.
          </p>
        ) : (
          box.available_dates.map((l) => (
            <div key={l.listing_id} className="flex items-center justify-between gap-2 border border-white/6 rounded-md px-3 py-2">
              <div className="text-xs text-[oklch(0.80_0.008_80)]" style={outfit}>
                <span className="font-semibold text-white">{formatDate(l.date)}</span>
                {" · "}
                <span className="text-gold-gradient font-semibold">{formatMXN(l.price)}</span>
                {l.description && <span className="text-[oklch(0.58_0.010_260)]"> · {l.description}</span>}
                {l.is_private && (
                  <span className="ml-2 inline-flex items-center gap-1 text-[oklch(0.72_0.12_75)]">
                    <Lock size={10} /> Privada
                  </span>
                )}
              </div>
              <div className="flex items-center gap-1 shrink-0">
                {l.is_private && (
                  <button
                    onClick={() => copyPrivateLink(l.listing_id)}
                    aria-label="Copiar enlace privado"
                    title="Copiar enlace privado"
                    className="text-[oklch(0.50_0.008_260)] hover:text-[oklch(0.72_0.12_75)] transition-colors"
                  >
                    <LinkIcon size={14} />
                  </button>
                )}
                <button
                  onClick={() => removeListing(l.date)}
                  aria-label="Eliminar publicación"
                  className="text-[oklch(0.50_0.008_260)] hover:text-red-400 transition-colors"
                >
                  <Trash2 size={14} />
                </button>
              </div>
            </div>
          ))
        )}
      </div>

      <ListingForm box={box} onDone={refresh} />
    </div>
  );
}
