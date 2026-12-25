/**
 * Rent-request dialog: renter fills in event details (occasion, affiliated
 * company, guest counts, catering) plus an optional note, and submits
 * POST /api/requests for a specific listing (box + date).
 */
import { useState } from "react";
import { useForm } from "react-hook-form";
import { zodResolver } from "@hookform/resolvers/zod";
import { z } from "zod";
import { useQueryClient } from "@tanstack/react-query";
import { toast } from "sonner";
import { navigate } from "wouter/use-browser-location";
import { post, ApiError, type FeedEntry, type RentRequest } from "@/lib/api";
import SocialMediaForm from "@/components/auth/SocialMediaForm";
import { formatMXN, formatDate } from "@/lib/format";
import {
  Dialog,
  DialogContent,
  DialogDescription,
  DialogFooter,
  DialogHeader,
  DialogTitle,
} from "@/components/ui/dialog";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
import { Textarea } from "@/components/ui/textarea";
import { Button } from "@/components/ui/button";
import { RadioGroup, RadioGroupItem } from "@/components/ui/radio-group";
import { ShieldCheck } from "lucide-react";

const outfit = { fontFamily: "'Outfit', sans-serif" } as const;

const requestSchema = z
  .object({
    event_type: z.string().min(1, "Indica el motivo del evento"),
    company: z.string().optional(),
    expected_guests: z
      .string()
      .min(1, "Ingresa el número esperado")
      .refine((v) => Number.isInteger(Number(v)) && Number(v) >= 1, "Número inválido"),
    max_guests: z
      .string()
      .min(1, "Ingresa el máximo")
      .refine((v) => Number.isInteger(Number(v)) && Number(v) >= 1, "Número inválido"),
    needs_catering: z.enum(["yes", "no"]),
    message: z.string().optional(),
  })
  .refine((data) => Number(data.max_guests) >= Number(data.expected_guests), {
    message: "El máximo debe ser mayor o igual al número esperado",
    path: ["max_guests"],
  });
type RequestValues = z.infer<typeof requestSchema>;

export default function RequestDialog({
  entry,
  onClose,
}: {
  entry: FeedEntry | null;
  onClose: () => void;
}) {
  const queryClient = useQueryClient();
  // The schema needs the palco's capacity, so it is built per entry.
  const capacity = entry?.capacity ?? Number.MAX_SAFE_INTEGER;
  const schema = requestSchema.superRefine((data, ctx) => {
    for (const field of ["expected_guests", "max_guests"] as const) {
      if (Number(data[field]) > capacity) {
        ctx.addIssue({ code: "custom", path: [field], message: `Este palco admite hasta ${capacity} personas` });
      }
    }
  });
  const form = useForm<RequestValues>({ resolver: zodResolver(schema) });
  const err = form.formState.errors;
  // Set when the API refused the request because the account has no social
  // account yet: the dialog swaps to a link-your-social step, then retries
  // the same request once it's saved.
  const [pendingValues, setPendingValues] = useState<RequestValues | null>(null);
  // Set once the request is sent: the dialog stays open with a clear
  // confirmation instead of vanishing (testers felt lost).
  const [sent, setSent] = useState<RentRequest | null>(null);

  const handleClose = () => {
    form.reset({ event_type: "", company: "", expected_guests: "", max_guests: "", message: "", needs_catering: undefined });
    setPendingValues(null);
    setSent(null);
    onClose();
  };

  const onSubmit = async (values: RequestValues) => {
    if (!entry) return;
    try {
      const created = await post<RentRequest>("/api/requests", {
        box_id: entry.box_id,
        date: entry.date,
        event_type: values.event_type.trim(),
        company: values.company?.trim() || "",
        expected_guests: Number(values.expected_guests),
        max_guests: Number(values.max_guests),
        needs_catering: values.needs_catering === "yes",
        message: values.message?.trim() || "",
      });
      queryClient.invalidateQueries({ queryKey: ["myRequests"] });
      setSent(created);
    } catch (e) {
      if (e instanceof ApiError && e.needsSocialMedia) {
        // Keep the dialog open and let the user link an account, then retry.
        setPendingValues(values);
        return;
      }
      handleClose();
      // Confirmation-gated 403s already get the central toast.
      if (!(e instanceof ApiError && e.needsConfirmation)) {
        toast.error(e instanceof Error ? e.message : "No se pudo enviar la solicitud");
      }
    }
  };

  return (
    <Dialog open={entry !== null} onOpenChange={(open) => !open && handleClose()}>
      <DialogContent className="bg-[oklch(0.13_0.007_260)] border-white/10 max-h-[90vh] overflow-y-auto">
        {sent ? (
          <>
            <DialogHeader>
              <DialogTitle style={{ fontFamily: "'Cormorant Garamond', serif" }} className="text-2xl">
                ¡Solicitud enviada!
              </DialogTitle>
              <DialogDescription style={outfit}>
                {entry && <>{entry.stadium_name} · {formatDate(entry.date)} · {formatMXN(entry.price)}</>}
              </DialogDescription>
            </DialogHeader>
            <div className="rounded-md border border-[oklch(0.72_0.12_75/35%)] bg-[oklch(0.72_0.12_75/10%)] p-4 text-sm text-[oklch(0.80_0.008_80)] space-y-2" style={outfit}>
              <p>El propietario ya recibió tu solicitud y tiene hasta 3 días para responder. Te avisaremos por correo.</p>
              <p>Cuando la acepte, podrás pagar desde Mis Reservas. No se cobra nada hasta entonces.</p>
            </div>
            <DialogFooter>
              <Button type="button" variant="ghost" onClick={handleClose} style={outfit}>
                Seguir explorando
              </Button>
              <Button type="button" className="btn-gold rounded-sm" onClick={() => { handleClose(); navigate("/mis-reservas"); }}>
                Ver Mis Reservas
              </Button>
            </DialogFooter>
          </>
        ) : (
        <>
        <DialogHeader>
          <DialogTitle style={{ fontFamily: "'Cormorant Garamond', serif" }} className="text-2xl">
            Solicitar esta suite
          </DialogTitle>
          <DialogDescription style={outfit}>
            {entry && (
              <>
                {entry.stadium_name} · {formatDate(entry.date)} ·{" "}
                <span className="text-[oklch(0.72_0.12_75)]">{formatMXN(entry.price)}</span>
                {" · "}Capacidad del palco: {entry.capacity}
                <br />
                El propietario verá esta información junto con tu historial de reservas.
              </>
            )}
          </DialogDescription>
        </DialogHeader>

        {pendingValues ? (
          <SocialMediaForm
            submitLabel="Guardar y enviar solicitud"
            onCancel={() => setPendingValues(null)}
            onLinked={() => {
              const values = pendingValues;
              setPendingValues(null);
              void onSubmit(values);
            }}
          />
        ) : (
        <form onSubmit={form.handleSubmit(onSubmit)} className="space-y-4">
          <div className="space-y-1.5">
            <Label className="text-xs text-[oklch(0.65_0.010_260)]" style={outfit}>
              Evento — ¿cuál es la ocasión?
            </Label>
            <Input placeholder="p. ej. Cumpleaños, boda, evento corporativo" {...form.register("event_type")} />
            {err.event_type && <p className="text-xs text-red-400" style={outfit}>{err.event_type.message}</p>}
          </div>

          <div className="space-y-1.5">
            <Label className="text-xs text-[oklch(0.65_0.010_260)]" style={outfit}>
              Empresa afiliada (opcional)
            </Label>
            <Input placeholder="Si aplica" {...form.register("company")} />
          </div>

          <div className="grid grid-cols-2 gap-4">
            <div className="space-y-1.5">
              <Label className="text-xs text-[oklch(0.65_0.010_260)]" style={outfit}>
                Invitados esperados
              </Label>
              <Input type="number" min="1" max={entry?.capacity} placeholder="p. ej. 10" {...form.register("expected_guests")} />
              {err.expected_guests && <p className="text-xs text-red-400" style={outfit}>{err.expected_guests.message}</p>}
            </div>
            <div className="space-y-1.5">
              <Label className="text-xs text-[oklch(0.65_0.010_260)]" style={outfit}>
                Máximo de invitados
              </Label>
              <Input type="number" min="1" max={entry?.capacity} placeholder="p. ej. 15" {...form.register("max_guests")} />
              {err.max_guests && <p className="text-xs text-red-400" style={outfit}>{err.max_guests.message}</p>}
            </div>
          </div>

          <div className="space-y-1.5">
            <Label className="text-xs text-[oklch(0.65_0.010_260)]" style={outfit}>
              Catering — ¿quieres que el propietario te comparta opciones?
            </Label>
            <RadioGroup
              value={form.watch("needs_catering") ?? undefined}
              onValueChange={(v) => form.setValue("needs_catering", v as "yes" | "no", { shouldValidate: true })}
              className="flex gap-6"
            >
              <label className="flex items-center gap-2 text-sm text-white" style={outfit}>
                <RadioGroupItem value="yes" /> Sí, compárteme opciones
              </label>
              <label className="flex items-center gap-2 text-sm text-white" style={outfit}>
                <RadioGroupItem value="no" /> No, lo resuelvo por mi cuenta
              </label>
            </RadioGroup>
            {err.needs_catering && <p className="text-xs text-red-400" style={outfit}>Selecciona una opción</p>}
            <p className="text-[11px] text-[oklch(0.50_0.008_260)]" style={outfit}>
              PalcosMX no ofrece catering; el propietario puede recomendarte proveedores y tú contratas directo.
            </p>
          </div>

          <div className="space-y-1.5">
            <Label className="text-xs text-[oklch(0.65_0.010_260)]" style={outfit}>
              Detalles adicionales (opcional)
            </Label>
            <Textarea
              placeholder="Agrega cualquier otra nota para el propietario"
              rows={3}
              style={outfit}
              {...form.register("message")}
            />
          </div>

          <div className="rounded-md border border-white/8 bg-white/[0.02] p-3 flex gap-2.5 text-xs text-[oklch(0.65_0.010_260)]" style={outfit}>
            <ShieldCheck size={15} className="text-[oklch(0.72_0.12_75)] shrink-0 mt-0.5" />
            <p>
              No se cobra nada hasta que el propietario acepte. El pago completo incluye un depósito en garantía
              que se te regresa después del evento, salvo que el propietario reclame parte por daños (con
              evidencia, y tienes 72 h para responder). Si cancelas con más de 7 días de anticipación, se
              conserva solo el anticipo; cancelaciones más cerca del evento retienen más del total.
            </p>
          </div>

          <DialogFooter>
            <Button type="button" variant="ghost" onClick={handleClose} style={outfit}>
              Cancelar
            </Button>
            <Button type="submit" disabled={form.formState.isSubmitting} className="btn-gold rounded-sm">
              {form.formState.isSubmitting ? "Enviando..." : "Enviar Solicitud"}
            </Button>
          </DialogFooter>
        </form>
        )}
        </>
        )}
      </DialogContent>
    </Dialog>
  );
}
