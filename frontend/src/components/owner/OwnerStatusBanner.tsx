/**
 * Tells an owner where their profile stands. Only verified owners can
 * publish dates; everyone else can still register suites and gets told
 * why publishing is blocked (the API refuses it too — this is the
 * friendly version of that 403).
 */
import { Clock, ShieldCheck, ShieldX } from "lucide-react";
import { useAuth } from "@/contexts/AuthContext";
import { Alert, AlertDescription, AlertTitle } from "@/components/ui/alert";

const outfit = { fontFamily: "'Outfit', sans-serif" } as const;

export const UNVERIFIED_OWNER_MESSAGE = "Tu perfil está en revisión. Podrás publicar cuando lo aprobemos.";

export default function OwnerStatusBanner({ className = "" }: { className?: string }) {
  const { user } = useAuth();
  const status = user?.owner?.status;
  if (!status || status === "verified") return null;

  if (status === "rejected") {
    return (
      <Alert className={`border-red-400/40 bg-red-400/10 text-left ${className}`}>
        <ShieldX className="text-red-400" />
        <AlertTitle style={outfit}>Perfil de propietario rechazado</AlertTitle>
        <AlertDescription style={outfit}>
          No puedes registrar ni publicar palcos con esta cuenta. Escríbenos si crees que es un error.
        </AlertDescription>
      </Alert>
    );
  }

  const Icon = status === "pending" ? Clock : ShieldCheck;
  return (
    <Alert className={`border-[oklch(0.72_0.12_75/40%)] bg-[oklch(0.72_0.12_75/10%)] text-left ${className}`}>
      <Icon className="text-[oklch(0.72_0.12_75)]" />
      <AlertTitle style={outfit}>
        {status === "pending" ? "Perfil en revisión" : "Perfil de propietario activado"}
      </AlertTitle>
      <AlertDescription style={outfit}>
        {status === "pending"
          ? UNVERIFIED_OWNER_MESSAGE
          : "Registra tu primer palco para enviarlo a revisión. " + UNVERIFIED_OWNER_MESSAGE}
      </AlertDescription>
    </Alert>
  );
}
