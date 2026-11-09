/**
 * Owner: one incoming rent request with renter context (name, note,
 * booking history) and accept/decline actions. Once the renter has paid
 * (reserved/paid) the owner can still cancel — with a full refund to the
 * renter — and after the event can claim part of the deposit for damages.
 */
import { useState } from "react";
import { useQueryClient } from "@tanstack/react-query";
import { toast } from "sonner";
import { Check, X, Ban, ShieldAlert } from "lucide-react";
import ConfirmDialog from "@/components/ConfirmDialog";
import { Input } from "@/components/ui/input";
import { post, type Box, type BoxRequest } from "@/lib/api";
import { formatDate } from "@/lib/format";
import StatusBadge from "@/components/StatusBadge";
import { Button } from "@/components/ui/button";
import { Textarea } from "@/components/ui/textarea";
import {
  Dialog,
  DialogContent,
  DialogDescription,
  DialogFooter,
  DialogHeader,
  DialogTitle,
} from "@/components/ui/dialog";

const outfit = { fontFamily: "'Outfit', sans-serif" } as const;

export default function RequestRow({ request, box }: { request: BoxRequest; box: Box }) {
  const queryClient = useQueryClient();
  const [busy, setBusy] = useState(false);
  const [rejectOpen, setRejectOpen] = useState(false);
  const [reason, setReason] = useState("");

  const refresh = () => {
    queryClient.invalidateQueries({ queryKey: ["myBoxes"] });
    queryClient.invalidateQueries({ queryKey: ["myRequests"] });
  };

  const accept = async () => {
    setBusy(true);
    try {
      await post(`/api/requests/${request.request_id}/accept`);
      toast.success(`Solicitud de ${request.renter_name} aceptada — el arrendatario ya puede pagar.`);
      refresh();
    } catch (e) {
      toast.error(e instanceof Error ? e.message : "No se pudo aceptar");
    } finally {
      setBusy(false);
    }
  };

  const reject = async () => {
    setBusy(true);
    try {
      await post(`/api/requests/${request.request_id}/reject`, reason.trim() ? { reason: reason.trim() } : {});
      toast.success("Solicitud rechazada.");
      setRejectOpen(false);
      refresh();
    } catch (e) {
      toast.error(e instanceof Error ? e.message : "No se pudo rechazar");
    } finally {
      setBusy(false);
    }
  };

  const [cancelOpen, setCancelOpen] = useState(false);
  const [claimOpen, setClaimOpen] = useState(false);
  const [claimAmount, setClaimAmount] = useState("");
  const [claimReason, setClaimReason] = useState("");
  const [claimEvidence, setClaimEvidence] = useState("");

  const act = async (fn: () => Promise<unknown>, ok: string, close: () => void) => {
    setBusy(true);
    try {
      await fn();
      toast.success(ok);
      close();
      refresh();
    } catch (e) {
      toast.error(e instanceof Error ? e.message : "La acción no se pudo completar");
    } finally {
      setBusy(false);
    }
  };
  const cancelBooking = () =>
    act(() => post(`/api/requests/${request.request_id}/cancel`, { reason: reason.trim() }), "Reserva cancelada; el arrendatario recibe el reembolso completo.", () => setCancelOpen(false));
  const claimDeposit = () =>
    act(() => post(`/api/requests/${request.request_id}/deposit/claim`, { amount: Number(claimAmount), reason: claimReason.trim(), evidence: claimEvidence }), "Reclamación registrada.", () => setClaimOpen(false));

  const paidLike = request.status === "reserved" || request.status === "paid";
  const eventPassed = request.date <= new Date().toISOString().slice(0, 10);
  const historyCount = request.renter_history?.length ?? 0;

  return (
    <div className="bg-[oklch(0.13_0.007_260)] border border-white/6 rounded-lg p-4 flex flex-wrap items-center gap-4 justify-between">
      <div className="min-w-52">
        <div className="text-sm text-white font-semibold" style={outfit}>
          {request.renter_name}
          <span className="text-[oklch(0.50_0.008_260)] font-normal">
            {" "}· {historyCount === 0 ? "sin historial" : `${historyCount} solicitud${historyCount === 1 ? "" : "es"} previa${historyCount === 1 ? "" : "s"}`}
          </span>
        </div>
        <div className="text-xs text-[oklch(0.58_0.010_260)] mt-0.5" style={outfit}>
          {formatDate(request.date)} · {box.description || "Suite Privada"}
          {box.location_in_stadium ? ` (${box.location_in_stadium})` : ""}
        </div>

        {(request.event_type || request.company || request.expected_guests != null) && (
          <div className="text-xs text-[oklch(0.75_0.008_80)] mt-1.5 space-y-0.5" style={outfit}>
            {request.event_type && (
              <div>
                <span className="text-[oklch(0.50_0.008_260)]">Evento: </span>
                {request.event_type}
              </div>
            )}
            {request.company && (
              <div>
                <span className="text-[oklch(0.50_0.008_260)]">Empresa: </span>
                {request.company}
              </div>
            )}
            {request.expected_guests != null && (
              <div>
                <span className="text-[oklch(0.50_0.008_260)]">Invitados: </span>
                {request.expected_guests}
                {request.max_guests != null && request.max_guests !== request.expected_guests
                  ? ` (máx. ${request.max_guests})`
                  : ""}
              </div>
            )}
            {request.needs_catering != null && (
              <div>
                <span className="text-[oklch(0.50_0.008_260)]">Catering: </span>
                {request.needs_catering ? "Pide opciones de catering (compártele contactos)" : "Lo resuelve por su cuenta"}
              </div>
            )}
          </div>
        )}

        {request.message && (
          <div className="text-xs text-[oklch(0.72_0.010_260)] italic mt-1" style={outfit}>
            "{request.message}"
          </div>
        )}
        {request.reject_reason && (
          <div className="text-xs text-red-300/80 mt-1" style={outfit}>
            {request.reject_reason}
          </div>
        )}
      </div>

      <div className="flex items-center gap-3">
        <StatusBadge status={request.status} />
        {paidLike && (
          <Button onClick={() => setCancelOpen(true)} disabled={busy} size="sm" variant="ghost" className="rounded-sm text-[oklch(0.58_0.010_260)] hover:text-red-300" style={outfit}>
            <Ban size={14} /> Cancelar
          </Button>
        )}
        {(request.status === "paid" || request.status === "completed") && eventPassed && (
          <Button onClick={() => setClaimOpen(true)} disabled={busy} size="sm" variant="outline" className="rounded-sm border-white/15" style={outfit}>
            <ShieldAlert size={14} /> Reclamar depósito
          </Button>
        )}
        {request.status === "pending" && (
          <div className="flex gap-2">
            <Button onClick={accept} disabled={busy} size="sm" className="btn-gold rounded-sm">
              <Check size={14} /> Aceptar
            </Button>
            <Button
              onClick={() => setRejectOpen(true)}
              disabled={busy}
              size="sm"
              variant="outline"
              className="rounded-sm border-white/15 hover:border-red-400/50 hover:text-red-300"
              style={outfit}
            >
              <X size={14} /> Rechazar
            </Button>
          </div>
        )}
      </div>

      <ConfirmDialog
        open={cancelOpen}
        onOpenChange={setCancelOpen}
        title="Cancelar la reserva"
        description={<>{request.renter_name} · {formatDate(request.date)}. Cancelar como propietario reembolsa al arrendatario todo lo que pagó y libera su depósito. La fecha vuelve a quedar libre, pero no se publica de nuevo sola.</>}
        confirmLabel="Cancelar reserva"
        busyLabel="Cancelando..."
        busy={busy}
        onConfirm={cancelBooking}
      >
        <Textarea value={reason} onChange={(e) => setReason(e.target.value)} placeholder="Motivo (el arrendatario lo verá)" rows={2} style={outfit} />
      </ConfirmDialog>

      <ConfirmDialog
        open={claimOpen}
        onOpenChange={setClaimOpen}
        title="Reclamar depósito en garantía"
        description={<>{request.renter_name} · {formatDate(request.date)}. Indica cuánto del depósito (20% del precio) retienes, por qué, y adjunta evidencia (enlaces a fotos, uno por línea, o una descripción). El arrendatario la recibirá y tendrá 72 horas para responder.</>}
        confirmLabel="Reclamar"
        busyLabel="Reclamando..."
        busy={busy}
        onConfirm={claimDeposit}
      >
        <div className="space-y-2">
          <Input type="number" min="1" step="0.01" placeholder="Monto (MXN)" value={claimAmount} onChange={(e) => setClaimAmount(e.target.value)} />
          <Textarea value={claimReason} onChange={(e) => setClaimReason(e.target.value)} placeholder="Motivo (daños, limpieza extra, etc.)" rows={2} style={outfit} />
          <Textarea value={claimEvidence} onChange={(e) => setClaimEvidence(e.target.value)} placeholder="Evidencia: enlaces a fotos (uno por línea) o descripción de los daños" rows={3} style={outfit} />
        </div>
      </ConfirmDialog>

      <Dialog open={rejectOpen} onOpenChange={setRejectOpen}>
        <DialogContent className="bg-[oklch(0.13_0.007_260)] border-white/10">
          <DialogHeader>
            <DialogTitle style={{ fontFamily: "'Cormorant Garamond', serif" }} className="text-2xl">
              Rechazar solicitud
            </DialogTitle>
            <DialogDescription style={outfit}>
              {request.renter_name} · {formatDate(request.date)} — el arrendatario verá el motivo.
            </DialogDescription>
          </DialogHeader>
          <Textarea
            value={reason}
            onChange={(e) => setReason(e.target.value)}
            placeholder="Motivo (opcional — se usa uno estándar si lo dejas vacío)"
            rows={2}
            style={outfit}
          />
          <DialogFooter>
            <Button variant="ghost" onClick={() => setRejectOpen(false)} style={outfit}>
              Cancelar
            </Button>
            <Button onClick={reject} disabled={busy} variant="destructive" className="rounded-sm">
              {busy ? "Rechazando..." : "Rechazar"}
            </Button>
          </DialogFooter>
        </DialogContent>
      </Dialog>
    </div>
  );
}
