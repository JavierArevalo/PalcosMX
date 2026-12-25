/**
 * /palco/:id — the direct link to one invite-only listing. An owner shares
 * this with a renter they already lined up outside the app; it never shows
 * up in /explorar or any feed (see engine.get_listing / available_boxes).
 * Anyone with the link can view and request it — no extra invite code, the
 * same access model as every other id in this app.
 */
import { useState } from "react";
import { useParams, useLocation } from "wouter";
import { useQuery } from "@tanstack/react-query";
import { toast } from "sonner";
import AppShell from "@/components/layout/AppShell";
import PageHeading from "@/components/PageHeading";
import ListingCard from "@/components/listings/ListingCard";
import RequestDialog from "@/components/listings/RequestDialog";
import { ListingGridSkeleton } from "@/components/FeaturedVenues";
import { api, ApiError, type FeedEntry } from "@/lib/api";
import { useAuth } from "@/contexts/AuthContext";

const outfit = { fontFamily: "'Outfit', sans-serif" } as const;

export default function PrivateListing() {
  const { id } = useParams<{ id: string }>();
  const { user } = useAuth();
  const [, navigate] = useLocation();
  const [requestTarget, setRequestTarget] = useState<FeedEntry | null>(null);

  const { data: entry, isLoading, error } = useQuery({
    queryKey: ["listing", id],
    queryFn: () => api<FeedEntry>(`/api/listings/${id}`),
    retry: false,
  });

  const handleRequest = () => {
    if (!entry) return;
    if (!user) {
      toast.info("Inicia sesión para solicitar esta suite.");
      navigate(`/acceso?next=/palco/${id}`);
      return;
    }
    if (entry.owner_id === user.id) {
      toast.error("Este palco es tuyo — solo puedes rentar palcos de otros propietarios.");
      return;
    }
    setRequestTarget(entry);
  };

  const notFound = error instanceof ApiError && error.status === 404;

  return (
    <AppShell>
      <PageHeading
        eyebrow="Enlace privado"
        title="Suite"
        accent="Reservada para ti"
        subtitle="Esta suite no aparece en Explorar — solo quien tenga este enlace puede verla."
      />

      {isLoading ? (
        <div className="max-w-sm">
          <ListingGridSkeleton />
        </div>
      ) : notFound || !entry ? (
        <p className="text-center text-[oklch(0.58_0.010_260)] italic py-16" style={outfit}>
          Este enlace ya no está disponible — puede que la fecha se haya retirado o ya tenga una reserva.
        </p>
      ) : (
        <div className="max-w-sm">
          <ListingCard entry={entry} index={0} actionLabel="Solicitar esta suite" onAction={handleRequest} />
        </div>
      )}

      <RequestDialog entry={requestTarget} onClose={() => setRequestTarget(null)} />
    </AppShell>
  );
}
