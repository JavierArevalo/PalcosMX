import { useEffect, type ReactNode } from "react";
import { useLocation } from "wouter";
import { useAuth } from "@/contexts/AuthContext";

/**
 * Route guard: redirects guests to /acceso and, with `owner`, accounts
 * that haven't started owner onboarding to the landing page once the
 * session check resolves. (Any account can rent, so there is no renter
 * guard; owner-ness is a capability, not an account type.)
 *
 * The render condition and the redirect below must agree, or the spinner
 * shows forever.
 */
export default function RequireAuth({
  owner = false,
  children,
}: {
  owner?: boolean;
  children: ReactNode;
}) {
  const { user, isLoading } = useAuth();
  const [location, navigate] = useLocation();
  const blocked = !!user && owner && !user.owner;

  useEffect(() => {
    if (isLoading) return;
    // Preserve the intended destination (e.g. an email link to /solicitudes)
    // through the login redirect.
    if (!user) navigate(`/acceso?next=${encodeURIComponent(location)}`);
    else if (blocked) navigate("/");
  }, [user, isLoading, blocked, navigate, location]);

  if (isLoading || !user || blocked) {
    return (
      <div className="min-h-screen flex items-center justify-center bg-[oklch(0.09_0.005_260)]">
        <div className="w-8 h-8 border-2 border-[oklch(0.72_0.12_75)] border-t-transparent rounded-full animate-spin" />
      </div>
    );
  }
  return <>{children}</>;
}
