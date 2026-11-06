/**
 * Session identity lives in the Flask session cookie; this context mirrors
 * GET /api/auth/me and exposes the auth mutations. `demoCode` holds the
 * simulated-email confirmation code so the confirm screen can display it.
 */
import { createContext, useContext, useState, type ReactNode } from "react";
import { flushSync } from "react-dom";
import { useQuery, useQueryClient } from "@tanstack/react-query";
import { api, post, put, ApiError, type Me, type SocialPlatform } from "@/lib/api";

export interface SignupPayload {
  name: string;
  email: string;
  password: string;
  location?: string;
  social_media?: Record<string, string>;
}

interface AuthContextValue {
  user: Me | null;
  isLoading: boolean;
  demoCode: string | null;
  login: (email: string, password: string) => Promise<Me>;
  signup: (payload: SignupPayload) => Promise<Me>;
  confirm: (code: string) => Promise<Me>;
  resendCode: () => Promise<void>;
  /** Start owner onboarding (idempotent): creates a draft owner profile. */
  startOwnerProfile: () => Promise<Me>;
  /** Link a social account after signup (required before the first request). */
  linkSocialMedia: (platform: SocialPlatform, handle: string) => Promise<Me>;
  /**
   * Re-read /me. The owner profile status changes outside this tab (manual
   * approval) and as a side effect of other calls (first suite → pending),
   * so screens that show it refresh on mount.
   */
  refresh: () => Promise<Me | null>;
  logout: () => Promise<void>;
}

const AuthContext = createContext<AuthContextValue | null>(null);

export function AuthProvider({ children }: { children: ReactNode }) {
  const queryClient = useQueryClient();
  const [demoCode, setDemoCode] = useState<string | null>(null);

  const { data: queriedUser = null, isLoading } = useQuery({
    queryKey: ["me"],
    queryFn: async (): Promise<Me | null> => {
      try {
        return await api<Me>("/api/auth/me");
      } catch (e) {
        if (e instanceof ApiError && e.status === 401) return null;
        throw e;
      }
    },
    staleTime: Infinity,
    retry: false,
  });

  // Callers navigate() right after setMe() resolves, and that navigation
  // mounts route guards (RequireAuth) that read `user` from this same
  // context. Routing the update only through the query cache isn't
  // guaranteed to be visible to those guards in the same synchronous tick,
  // which let them see a stale `null` and bounce back to /acceso (fixed
  // only by submitting again). A plain useState override, set with
  // flushSync, IS guaranteed by React to commit before the next line runs —
  // so `user` reads it in preference to the query result whenever it's set.
  const [override, setOverride] = useState<{ value: Me | null } | null>(null);
  const user = override ? override.value : queriedUser;

  const setMe = (me: Me | null) => {
    flushSync(() => setOverride({ value: me }));
    queryClient.setQueryData(["me"], me);
  };

  const value: AuthContextValue = {
    user,
    isLoading,
    demoCode,

    async login(email, password) {
      const me = await post<Me>("/api/auth/login", { email, password });
      setMe(me);
      return me;
    },

    async signup(payload) {
      const me = await post<Me>("/api/auth/signup", payload);
      setDemoCode(me.demo_confirmation_code ?? null);
      setMe(me);
      return me;
    },

    async confirm(code) {
      const me = await post<Me>("/api/auth/confirm", { code });
      setDemoCode(null);
      setMe(me);
      return me;
    },

    async resendCode() {
      // demo_confirmation_code is only present when there's no real email
      // configured server-side (see auth.py's _confirmation_response).
      const res = await post<{ demo_confirmation_code?: string }>("/api/auth/resend-code");
      setDemoCode(res.demo_confirmation_code ?? null);
    },

    async refresh() {
      try {
        const me = await api<Me>("/api/auth/me");
        setMe(me);
        return me;
      } catch (e) {
        if (e instanceof ApiError && e.status === 401) {
          setMe(null);
          return null;
        }
        throw e;
      }
    },

    async startOwnerProfile() {
      const me = await post<Me>("/api/auth/owner-profile");
      setMe(me);
      return me;
    },

    async linkSocialMedia(platform, handle) {
      const me = await put<Me>("/api/auth/social-media", { platform, handle });
      setMe(me);
      return me;
    },

    async logout() {
      await post("/api/auth/logout");
      setDemoCode(null);
      setMe(null);
      // Per-account data must not leak into the next session.
      queryClient.removeQueries({ queryKey: ["myRequests"] });
      queryClient.removeQueries({ queryKey: ["myBoxes"] });
    },
  };

  return <AuthContext.Provider value={value}>{children}</AuthContext.Provider>;
}

export function useAuth(): AuthContextValue {
  const ctx = useContext(AuthContext);
  if (!ctx) throw new Error("useAuth must be used within AuthProvider");
  return ctx;
}
