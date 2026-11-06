/**
 * /publicar — "Publica tu palco" for a logged-in account: starts owner
 * onboarding (POST /api/auth/owner-profile, idempotent) and continues to
 * /bienvenida. Guests never render this: RequireAuth sends them to
 * /acceso?next=/publicar, and signup + confirmation bring them back here.
 */
import { useEffect, useRef } from "react";
import { useLocation } from "wouter";
import { toast } from "sonner";
import { useAuth } from "@/contexts/AuthContext";

export default function BecomeOwner() {
  const { user, startOwnerProfile } = useAuth();
  const [, navigate] = useLocation();
  const started = useRef(false);

  useEffect(() => {
    if (!user || started.current) return;
    started.current = true;
    if (user.owner) {
      navigate(user.owner.status === "draft" ? "/bienvenida" : "/mis-palcos", { replace: true });
      return;
    }
    startOwnerProfile()
      .then(() => navigate("/bienvenida", { replace: true }))
      .catch((e) => {
        toast.error(e instanceof Error ? e.message : "No se pudo activar tu perfil de propietario");
        navigate("/", { replace: true });
      });
  }, [user, startOwnerProfile, navigate]);

  return (
    <div className="min-h-screen flex items-center justify-center bg-[oklch(0.09_0.005_260)]">
      <div className="w-8 h-8 border-2 border-[oklch(0.72_0.12_75)] border-t-transparent rounded-full animate-spin" />
    </div>
  );
}
