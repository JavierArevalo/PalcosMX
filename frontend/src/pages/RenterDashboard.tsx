/**
 * /mis-reservas — the renter's request lifecycle:
 * pending → accepted (pay) → paid (instructions) → completed (survey).
 * Includes the editable preferences card.
 *
 * Payment goes through Stripe Checkout: the pay button asks the API for a
 * Checkout URL and sends the renter there; Stripe brings them back here
 * with ?checkout=success&request=…&session_id=…, which we confirm with the
 * API. Far-out events take a reservation fee now and the balance later
 * (automatically, or here if the card was declined); near events are paid
 * in full. The API tells us the plan and the cancellation refund up front
 * so the buttons can say exactly what will happen. Without Stripe
 * configured server-side the API simulates the payment and returns no URL.
 */
import { useEffect, useRef, useState } from "react";
import { useLocation, useSearch } from "wouter";
import { useQuery, useQueryClient } from "@tanstack/react-query";
import { toast } from "sonner";
import { CreditCard, ScrollText, MessageSquareHeart, Ban, Share2 } from "lucide-react";
import ConfirmDialog from "@/components/ConfirmDialog";
import { Textarea } from "@/components/ui/textarea";
import AppShell from "@/components/layout/AppShell";
import PageHeading from "@/components/PageHeading";
import StatusBadge from "@/components/StatusBadge";
import SurveyDialog from "@/components/renter/SurveyDialog";
import PreferencesForm from "@/components/renter/PreferencesForm";
import { useAuth } from "@/contexts/AuthContext";
import { api, post, type CheckoutStart, type RentRequest } from "@/lib/api";
import { formatMXN, formatDate } from "@/lib/format";
import { Button } from "@/components/ui/button";
import { Skeleton } from "@/components/ui/skeleton";

const outfit = { fontFamily: "'Outfit', sans-serif" } as const;
const serif = { fontFamily: "'Cormorant Garamond', serif" } as const;

function RequestCard({ request, onSurvey }: { request: RentRequest; onSurvey: (id: string) => void }) {
  const queryClient = useQueryClient();
  const [busy, setBusy] = useState(false);

  const refresh = () => queryClient.invalidateQueries({ queryKey: ["myRequests"] });

  const run = async (fn: () => Promise<unknown>, successMsg?: string) => {
    setBusy(true);
    try {
      await fn();
      if (successMsg) toast.success(successMsg);
      refresh();
    } catch (e) {
      toast.error(e instanceof Error ? e.message : "La acción no se pudo completar");
    } finally {
      setBusy(false);
    }
  };

  // Paying is what locks in the date: any other pending request for this
  // box/date gets auto-rejected only once payment is confirmed (see
  // process_payment), not when the owner first accepted this one.
  const pay = async () => {
    setBusy(true);
    try {
      const started = await post<CheckoutStart>(`/api/requests/${request.id}/checkout`);
      if (started.url) {
        window.location.assign(started.url); // off to Stripe Checkout
        return;
      }
      toast.success("Pago confirmado — tu suite está reservada.");
      refresh();
    } catch (e) {
      toast.error(e instanceof Error ? e.message : "No se pudo iniciar el pago");
    } finally {
      setBusy(false);
    }
  };

  const [cancelOpen, setCancelOpen] = useState(false);
  const [respondOpen, setRespondOpen] = useState(false);
  const [response, setResponse] = useState("");
  const respond = () =>
    run(() => post(`/api/requests/${request.id}/deposit/claim/respond`, { message: response.trim() }), "Respuesta enviada; revisaremos la reclamación.").then(() => setRespondOpen(false));
  const cancel = () =>
    run(() => post(`/api/requests/${request.id}/cancel`, {}), "Reserva cancelada.").then(() => setCancelOpen(false));

  const plan = request.payment_plan;
  const pay_ = request.payment;
  // Older records stored the deposit as a number; only the object form has a status.
  const deposit = typeof pay_?.deposit === "object" ? pay_.deposit : undefined;
  const payLabel = plan
    ? plan.mode === "reservation"
      ? `Reservar con anticipo de ${formatMXN(plan.charge_now)}`
      : `Pagar ${formatMXN(plan.charge_now)} con tarjeta`
    : "Pagar con tarjeta";
  const canCancel = request.status === "accepted" || request.status === "reserved" || request.status === "paid";

  // Not real payment-splitting (one card still pays the real charge) — just
  // a WhatsApp message so the organizer can collect from their group outside
  // the app, which is what testers were already doing by hand.
  const shareChipIn = () => {
    const chargeNow = plan?.charge_now ?? request.price;
    const guests = request.expected_guests;
    const perPerson = guests && guests > 0 ? chargeNow / guests : null;
    const lines = [
      `Vamos a rentar un palco para el ${formatDate(request.date)}${request.event_type ? ` (${request.event_type})` : ""}.`,
      perPerson
        ? `Entre ${guests} personas serían ${formatMXN(perPerson)} cada uno (total ${formatMXN(chargeNow)}).`
        : `El total a pagar ahora es ${formatMXN(chargeNow)}.`,
      "Mándame tu parte cuando puedas 🙌",
    ];
    window.open(`https://wa.me/?text=${encodeURIComponent(lines.join(" "))}`, "_blank", "noopener,noreferrer");
  };

  const instructions = () => run(() => api(`/api/requests/${request.id}/instructions`));

  return (
    <div className="bg-[oklch(0.13_0.007_260)] border border-white/6 rounded-lg p-5 flex flex-col gap-3">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <div>
          <div className="text-lg font-semibold text-white" style={serif}>
            {formatDate(request.date)} · <span className="text-gold-gradient">{formatMXN(request.price)}</span>
          </div>
          {request.event_type && (
            <div className="text-xs text-[oklch(0.58_0.010_260)] mt-0.5" style={outfit}>
              {request.event_type}
              {request.company ? ` · ${request.company}` : ""}
              {request.expected_guests != null ? ` · ${request.expected_guests} invitados` : ""}
            </div>
          )}
          {request.message && (
            <div className="text-xs text-[oklch(0.58_0.010_260)] italic mt-0.5" style={outfit}>
              "{request.message}"
            </div>
          )}
        </div>
        <StatusBadge status={request.status} />
      </div>

      {request.reject_reason && (
        <p className="text-xs text-red-300/80" style={outfit}>
          {request.reject_reason}
        </p>
      )}

      {request.instructions && (
        <p className="text-xs text-[oklch(0.75_0.008_80)] bg-white/5 border border-white/8 rounded-md p-3 leading-relaxed" style={outfit}>
          {request.instructions}
        </p>
      )}

      {/* Money status */}
      {request.status === "accepted" && pay_?.pay_by && (
        <p className="text-xs text-[oklch(0.82_0.10_80)]" style={outfit}>
          Paga antes del {new Date(pay_.pay_by).toLocaleString("es-MX", { timeZone: "America/Mexico_City", dateStyle: "medium", timeStyle: "short" })} o la aceptación vence.
        </p>
      )}
      {request.status === "accepted" && plan && (
        <p className="text-xs text-[oklch(0.58_0.010_260)]" style={outfit}>
          {plan.mode === "reservation"
            ? `El saldo de ${formatMXN(plan.balance)} se cobrará a la misma tarjeta el ${formatDate(plan.balance_due_at!.slice(0, 10))}. Después retendremos un depósito en garantía de ${formatMXN(plan.deposit)} que se libera tras el evento.`
            : `Retendremos un depósito en garantía de ${formatMXN(plan.deposit)} en tu tarjeta, liberado tras el evento.`}
        </p>
      )}
      {request.status === "reserved" && pay_ && (
        <p className="text-xs text-[oklch(0.75_0.008_80)]" style={outfit}>
          Anticipo de {formatMXN(pay_.paid_total ?? 0)} pagado.{" "}
          {pay_.balance_status === "action_required" ? (
            <span className="text-red-300">
              No pudimos cobrar el saldo de {formatMXN(pay_.balance ?? 0)}; págalo antes del{" "}
              {formatDate((pay_.balance_deadline ?? "").slice(0, 10))} o la reserva se cancela.
            </span>
          ) : (
            <>Saldo de {formatMXN(pay_.balance ?? 0)} programado para el {formatDate((pay_.balance_due_at ?? "").slice(0, 10))}.</>
          )}
        </p>
      )}
      {(request.status === "paid" || request.status === "completed") && deposit && (
        <p className="text-xs text-[oklch(0.58_0.010_260)]" style={outfit}>
          {deposit.status === "pending" && `Dos días antes del evento retendremos un depósito en garantía de ${formatMXN(deposit.amount)} en tu tarjeta; se libera tras el evento.`}
          {deposit.status === "authorized" && `Depósito en garantía de ${formatMXN(deposit.amount)} retenido en tu tarjeta; se libera tras el evento.`}
          {deposit.status === "released" && `Depósito en garantía de ${formatMXN(deposit.amount)} liberado.`}
          {deposit.status === "captured" && `El propietario reclamó ${formatMXN(deposit.captured_amount ?? 0)} del depósito: ${deposit.claim_reason}`}
          {deposit.status === "captured" && deposit.claim_status === "disputed" && " · Tu respuesta está en revisión."}
          {(deposit.status === "failed" || (deposit.status !== "authorized" && deposit.status !== "released" && deposit.status !== "captured" && deposit.status !== "pending" && deposit.status !== "not_required")) &&
            "No se pudo retener el depósito en garantía — te contactaremos."}
        </p>
      )}
      {request.status === "cancelled" && pay_?.cancellation && (
        <p className="text-xs text-[oklch(0.58_0.010_260)]" style={outfit}>
          {pay_.cancellation.by === "owner" ? "Cancelada por el propietario. " : pay_.cancellation.by === "system" ? "Cancelada por saldo sin pagar. " : "Cancelaste esta reserva. "}
          Reembolso: {formatMXN(pay_.refunded_total ?? 0)}
          {(pay_.kept_total ?? 0) > 0 ? ` · retenido: ${formatMXN(pay_.kept_total ?? 0)}` : ""}.
        </p>
      )}

      {/* Actions per status */}
      <div className="flex flex-wrap gap-2">
        {request.status === "accepted" && (
          <Button onClick={pay} disabled={busy} size="sm" className="btn-gold rounded-sm">
            <CreditCard size={14} /> {busy ? "Redirigiendo a Stripe..." : payLabel}
          </Button>
        )}
        {request.status === "accepted" && (request.expected_guests ?? 0) > 1 && (
          <Button onClick={shareChipIn} size="sm" variant="outline" className="rounded-sm">
            <Share2 size={14} /> Compartir con tu grupo
          </Button>
        )}
        {request.status === "reserved" && pay_?.balance_status !== "paid" && (
          <Button onClick={pay} disabled={busy} size="sm" className={pay_?.balance_status === "action_required" ? "btn-gold rounded-sm" : "rounded-sm"} variant={pay_?.balance_status === "action_required" ? "default" : "outline"}>
            <CreditCard size={14} /> {busy ? "Redirigiendo a Stripe..." : `Pagar saldo ahora (${formatMXN(pay_?.balance ?? 0)})`}
          </Button>
        )}
        {deposit?.status === "captured" && deposit.claim_status === "open" && (
          <Button onClick={() => setRespondOpen(true)} disabled={busy} size="sm" variant="outline" className="rounded-sm border-white/15" style={outfit}>
            Responder a la reclamación
          </Button>
        )}
        {canCancel && request.cancellation && (
          <Button onClick={() => setCancelOpen(true)} disabled={busy} size="sm" variant="ghost" className="rounded-sm text-[oklch(0.58_0.010_260)] hover:text-red-300" style={outfit}>
            <Ban size={14} /> Cancelar reserva
          </Button>
        )}
        {request.status === "paid" && (
          <Button onClick={instructions} disabled={busy} size="sm" variant="outline" className="rounded-sm border-[oklch(0.72_0.12_75/40%)] text-[oklch(0.82_0.10_80)]" style={outfit}>
            <ScrollText size={14} /> Ver instrucciones de acceso
          </Button>
        )}
        {deposit?.status === "captured" && (
          <ConfirmDialog
            open={respondOpen}
            onOpenChange={setRespondOpen}
            title="Responder a la reclamación"
            description={<>El propietario reclamó {formatMXN(deposit.captured_amount ?? 0)}: {deposit.claim_reason}. Cuéntanos tu versión; PalcosMX revisará ambas y decidirá el reembolso.</>}
            confirmLabel="Enviar respuesta"
            busyLabel="Enviando..."
            busy={busy}
            destructive={false}
            onConfirm={respond}
          >
            <Textarea value={response} onChange={(e) => setResponse(e.target.value)} placeholder="Tu respuesta" rows={3} style={outfit} />
          </ConfirmDialog>
        )}
        {request.cancellation && (
          <ConfirmDialog
            open={cancelOpen}
            onOpenChange={setCancelOpen}
            title="Cancelar reserva"
            description={
              <>
                {formatDate(request.date)} · {formatMXN(request.price)}. {request.cancellation.text}
                <br />
                Se te reembolsan <span className="text-white">{formatMXN(request.cancellation.refund)}</span>
                {request.cancellation.kept > 0 ? <> y se retienen {formatMXN(request.cancellation.kept)}</> : null}.
                {deposit?.status === "authorized" ? " El depósito en garantía se libera." : ""}
              </>
            }
            confirmLabel="Sí, cancelar"
            busyLabel="Cancelando..."
            busy={busy}
            onConfirm={cancel}
          />
        )}
        {request.status === "completed" && !request.survey && (
          <Button onClick={() => onSurvey(request.id)} size="sm" variant="outline" className="rounded-sm border-white/15" style={outfit}>
            <MessageSquareHeart size={14} /> Dejar comentarios
          </Button>
        )}
        {request.status === "completed" && request.survey && (
          <span className="text-xs text-[oklch(0.58_0.010_260)]" style={outfit}>
            ¡Gracias por tus comentarios!
          </span>
        )}
      </div>
    </div>
  );
}

/** Handles the return from Stripe Checkout (success or cancel). */
function useCheckoutReturn() {
  const queryClient = useQueryClient();
  const search = useSearch();
  const [, navigate] = useLocation();
  const handled = useRef(false);

  useEffect(() => {
    const params = new URLSearchParams(search);
    const outcome = params.get("checkout");
    const requestId = params.get("request");
    if (!outcome || !requestId || handled.current) return;
    handled.current = true;
    // Drop the query string so a reload doesn't re-run this.
    navigate("/mis-reservas", { replace: true });

    if (outcome === "cancel") {
      toast.info("Pago cancelado. Tu solicitud sigue aceptada; puedes pagar cuando quieras.");
      return;
    }
    const sessionId = params.get("session_id");
    if (!sessionId) return;
    post<RentRequest>(`/api/requests/${requestId}/checkout/confirm`, { session_id: sessionId })
      .then(() => {
        toast.success("Pago confirmado — tu suite está reservada.");
        queryClient.invalidateQueries({ queryKey: ["myRequests"] });
      })
      .catch((e) => {
        toast.error(e instanceof Error ? e.message : "No se pudo confirmar el pago");
        queryClient.invalidateQueries({ queryKey: ["myRequests"] });
      });
  }, [search, navigate, queryClient]);
}

export default function RenterDashboard() {
  const { user } = useAuth();
  const [surveyTarget, setSurveyTarget] = useState<string | null>(null);
  useCheckoutReturn();
  const { data: requests, isLoading } = useQuery({
    queryKey: ["myRequests"],
    queryFn: () => api<RentRequest[]>("/api/my/requests"),
  });

  // Preferences drive the "Sugeridos"/"Cerca de mí" feed personalization;
  // every account can rent, so every account has them.
  const showPreferences = !!user;

  return (
    <AppShell>
      <PageHeading
        eyebrow="Mi Cuenta"
        title="Mis"
        accent="Reservas"
        subtitle="Sigue tus solicitudes: del envío al pago y las instrucciones de acceso."
      />

      <div className={showPreferences ? "grid grid-cols-1 lg:grid-cols-3 gap-8 items-start" : ""}>
        {/* Requests */}
        <div className={showPreferences ? "lg:col-span-2 space-y-4" : "space-y-4 max-w-4xl"}>
          {isLoading ? (
            Array.from({ length: 3 }).map((_, i) => <Skeleton key={i} className="h-28 w-full rounded-lg" />)
          ) : requests && requests.length > 0 ? (
            requests.map((r) => <RequestCard key={r.id} request={r} onSurvey={setSurveyTarget} />)
          ) : (
            <p className="text-[oklch(0.58_0.010_260)] italic py-8" style={outfit}>
              Aún no tienes solicitudes — explora los palcos disponibles para enviar la primera.
            </p>
          )}
        </div>

        {/* Preferences (renters only) */}
        {showPreferences && (
          <div className="bg-[oklch(0.13_0.007_260)] border border-white/6 rounded-lg p-6">
            <h2 className="text-2xl font-semibold text-white mb-4" style={serif}>
              Mis <span className="text-gold-gradient italic">Preferencias</span>
            </h2>
            <PreferencesForm />
          </div>
        )}
      </div>

      <SurveyDialog requestId={surveyTarget} onClose={() => setSurveyTarget(null)} />
    </AppShell>
  );
}
