/**
 * /mis-reservas — the renter's request lifecycle:
 * pending → accepted (pay) → paid (instructions) → completed (survey).
 * Includes the editable preferences card.
 *
 * Payment goes through Stripe Checkout: "Pagar con tarjeta" asks the API
 * for a Checkout URL and sends the renter there; Stripe brings them back
 * here with ?checkout=success&request=…&session_id=…, which we confirm with
 * the API before showing the booking as paid. Without Stripe configured
 * server-side the API simulates the payment and returns no URL.
 */
import { useEffect, useRef, useState } from "react";
import { useLocation, useSearch } from "wouter";
import { useQuery, useQueryClient } from "@tanstack/react-query";
import { toast } from "sonner";
import { CreditCard, ScrollText, MessageSquareHeart } from "lucide-react";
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

  const deposit = Math.round(request.price * 0.2 * 100) / 100;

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

      {/* Actions per status */}
      <div className="flex flex-wrap gap-2">
        {request.status === "accepted" && (
          <Button onClick={pay} disabled={busy} size="sm" className="btn-gold rounded-sm">
            <CreditCard size={14} />
            {busy ? "Redirigiendo a Stripe..." : `Pagar con tarjeta (${formatMXN(request.price)} + ${formatMXN(deposit)} de depósito)`}
          </Button>
        )}
        {request.status === "paid" && request.payment?.provider === "stripe" && (
          <span className="self-center text-xs text-[oklch(0.58_0.010_260)]" style={outfit}>
            {request.payment.deposit_status === "authorized"
              ? `Depósito de ${formatMXN(request.payment.deposit ?? deposit)} retenido en tu tarjeta.`
              : request.payment.deposit_status === "failed"
                ? "No se pudo retener el depósito — te contactaremos."
                : null}
          </span>
        )}
        {request.status === "paid" && (
          <Button onClick={instructions} disabled={busy} size="sm" variant="outline" className="rounded-sm border-[oklch(0.72_0.12_75/40%)] text-[oklch(0.82_0.10_80)]" style={outfit}>
            <ScrollText size={14} /> Ver instrucciones de acceso
          </Button>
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
      .catch((e) => toast.error(e instanceof Error ? e.message : "No se pudo confirmar el pago"));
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
