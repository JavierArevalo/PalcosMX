/**
 * Onboarding step 3: publish available date(s) for the box created in
 * step 2. Each "Agregar fecha" posts immediately (same endpoint as the
 * dashboard's listing creation) so the owner sees instant confirmation,
 * and can add several dates before finishing.
 */
import { useEffect, useState } from "react";
import { useForm } from "react-hook-form";
import { zodResolver } from "@hookform/resolvers/zod";
import { z } from "zod";
import { useQuery, useQueryClient } from "@tanstack/react-query";
import { toast } from "sonner";
import { CalendarPlus, Check, Lock, Link as LinkIcon } from "lucide-react";
import { api, post, type Box, type StadiumEvent } from "@/lib/api";
import { Input } from "@/components/ui/input";
import { Button } from "@/components/ui/button";
import { Label } from "@/components/ui/label";
import { Checkbox } from "@/components/ui/checkbox";
import { DatePicker } from "@/components/ui/date-picker";
import { formatDate, formatMXN } from "@/lib/format";
import { useAuth } from "@/contexts/AuthContext";

const outfit = { fontFamily: "'Outfit', sans-serif" } as const;

const listingSchema = z.object({
  date: z.string().min(1, "Elige una fecha"),
  price: z
    .string()
    .min(1, "Ingresa el precio")
    .refine((v) => Number(v) > 0, "Precio inválido"),
  description: z.string().optional(),
  is_private: z.boolean().optional(),
});
type ListingValues = z.infer<typeof listingSchema>;

type AddedListing = { listing_id: string; date: string; price: number; is_private?: boolean };

function copyPrivateLink(listingId: string) {
  const url = `${window.location.origin}/palco/${listingId}`;
  navigator.clipboard.writeText(url)
    .then(() => toast.success("Enlace copiado — compártelo con tu arrendatario."))
    .catch(() => toast.error("No se pudo copiar el enlace"));
}

export default function OnboardingAvailabilityStep({ box, onFinish }: { box: Box; onFinish: () => void }) {
  const queryClient = useQueryClient();
  const { user } = useAuth();
  const [added, setAdded] = useState<AddedListing[]>([]);

  const form = useForm<ListingValues>({
    resolver: zodResolver(listingSchema),
  });
  // Known events at this stadium: picking a date fills the event name, and
  // the list doubles as a shortcut to publish on event days.
  const { data: stadiumEvents } = useQuery({
    queryKey: ["stadiumEvents", box.stadium_id],
    queryFn: () => api<StadiumEvent[]>(`/api/stadiums/${box.stadium_id}/events`),
  });
  const date = form.watch("date");
  const knownEvent = stadiumEvents?.find((e) => e.date === date)?.event;
  useEffect(() => {
    if (knownEvent && !form.getValues("description")) form.setValue("description", knownEvent);
  }, [knownEvent, form]);

  const onSubmit = async (values: ListingValues) => {
    try {
      const listing = await post<AddedListing>(`/api/boxes/${box.id}/listings`, {
        date: values.date,
        price: Number(values.price),
        description: values.description || "",
        is_private: values.is_private ?? false,
      });
      setAdded((prev) => [...prev, listing]);
      toast.success("Fecha publicada.");
      if (values.is_private) copyPrivateLink(listing.listing_id);
      form.reset({ date: "", price: "", description: "", is_private: false });
      queryClient.invalidateQueries({ queryKey: ["myBoxes"] });
    } catch (e) {
      toast.error(e instanceof Error ? e.message : "No se pudo publicar la fecha");
    }
  };

  const err = form.formState.errors;

  // Publishing needs a verified profile; while it is under review the
  // banner above already says so, so don't show a form that would fail.
  if (user?.owner?.status !== "verified") {
    return (
      <div className="space-y-6">
        <p className="text-sm text-[oklch(0.65_0.010_260)]" style={outfit}>
          Tu palco quedó registrado. En cuanto aprobemos tu perfil te avisaremos por correo y
          podrás publicar fechas desde <strong className="text-white">Mis Palcos</strong>.
        </p>
        <Button onClick={onFinish} className="btn-gold w-full py-5 rounded-sm text-sm">
          Entendido
        </Button>
      </div>
    );
  }

  return (
    <div className="space-y-6">
      <form onSubmit={form.handleSubmit(onSubmit)} className="space-y-4">
        <div className="space-y-1.5">
          <Label className="text-xs text-[oklch(0.65_0.010_260)]" style={outfit}>Fecha disponible</Label>
          <DatePicker
            value={form.watch("date") ?? ""}
            onChange={(v) => form.setValue("date", v, { shouldValidate: true })}
            min={new Date().toISOString().slice(0, 10)}
          />
          {err.date && <p className="text-xs text-red-400" style={outfit}>{err.date.message}</p>}
        </div>

        <div className="space-y-1.5">
          <Label className="text-xs text-[oklch(0.65_0.010_260)]" style={outfit}>Precio (MXN)</Label>
          <Input type="number" min="1" step="0.01" placeholder="p. ej. 8500" {...form.register("price")} />
          {err.price && <p className="text-xs text-red-400" style={outfit}>{err.price.message}</p>}
        </div>

        <div className="space-y-1.5">
          <Label className="text-xs text-[oklch(0.65_0.010_260)]" style={outfit}>Evento (opcional)</Label>
          <Input placeholder="p. ej. Clásico de Liga MX" {...form.register("description")} />
          {knownEvent && (
            <p className="text-[11px] text-[oklch(0.72_0.12_75)]" style={outfit}>Ese día hay: {knownEvent}</p>
          )}
        </div>
        {stadiumEvents && stadiumEvents.length > 0 && (
          <div className="space-y-1.5">
            <Label className="text-xs text-[oklch(0.65_0.010_260)]" style={outfit}>Próximos eventos en este estadio</Label>
            <div className="flex flex-wrap gap-2">
              {stadiumEvents.slice(0, 6).map((e) => (
                <button
                  key={e.date}
                  type="button"
                  onClick={() => { form.setValue("date", e.date, { shouldValidate: true }); form.setValue("description", e.event); }}
                  className="px-2.5 py-1 rounded-sm border border-white/10 text-[11px] text-[oklch(0.80_0.008_80)] hover:border-[oklch(0.72_0.12_75/40%)]"
                  style={outfit}
                >
                  {formatDate(e.date)} · {e.event}
                </button>
              ))}
            </div>
          </div>
        )}

        <label className="flex items-center gap-2 text-xs text-[oklch(0.65_0.010_260)] cursor-pointer" style={outfit}>
          <Checkbox
            checked={form.watch("is_private") ?? false}
            onCheckedChange={(checked) => form.setValue("is_private", checked === true)}
          />
          Privada — solo visible por enlace directo, no aparece en Explorar
        </label>

        <Button
          type="submit"
          disabled={form.formState.isSubmitting}
          variant="outline"
          className="w-full py-5 rounded-sm text-sm gap-2"
        >
          <CalendarPlus size={16} />
          {form.formState.isSubmitting ? "Publicando..." : "Agregar fecha"}
        </Button>
      </form>

      {added.length > 0 && (
        <div className="space-y-2">
          {added.map((l) => (
            <div
              key={l.listing_id}
              className="flex items-center justify-between rounded-md border border-white/6 px-3 py-2 text-xs"
              style={outfit}
            >
              <span className="flex items-center gap-2 text-white">
                <Check size={14} className="text-[oklch(0.72_0.12_75)]" />
                {formatDate(l.date)}
                {l.is_private && (
                  <span className="inline-flex items-center gap-1 text-[oklch(0.72_0.12_75)]">
                    <Lock size={10} /> Privada
                  </span>
                )}
              </span>
              <span className="flex items-center gap-2">
                <span className="text-[oklch(0.58_0.010_260)]">{formatMXN(l.price)}</span>
                {l.is_private && (
                  <button
                    type="button"
                    onClick={() => copyPrivateLink(l.listing_id)}
                    aria-label="Copiar enlace privado"
                    title="Copiar enlace privado"
                    className="text-[oklch(0.50_0.008_260)] hover:text-[oklch(0.72_0.12_75)] transition-colors"
                  >
                    <LinkIcon size={14} />
                  </button>
                )}
              </span>
            </div>
          ))}
        </div>
      )}

      <Button onClick={onFinish} className="btn-gold w-full py-5 rounded-sm text-sm">
        {added.length > 0 ? "Terminar" : "Terminar sin publicar fechas"}
      </Button>
    </div>
  );
}
