/**
 * Thin fetch wrapper for the Flask API. Session-cookie auth: the Vite dev
 * proxy (and Flask itself in prod) keeps everything same-origin.
 */
import { toast } from "sonner";
import { navigate } from "wouter/use-browser-location";

export class ApiError extends Error {
  status: number;
  needsConfirmation: boolean;
  /** The account must link a social account before requesting a suite. */
  needsSocialMedia: boolean;
  /** The action needs an owner profile the account doesn't have yet. */
  needsOwnerProfile: boolean;
  /** Set when an owner action was refused because of the profile status. */
  ownerStatus: OwnerStatus | null;

  constructor(
    message: string,
    status: number,
    flags: {
      needsConfirmation?: boolean;
      needsSocialMedia?: boolean;
      needsOwnerProfile?: boolean;
      ownerStatus?: OwnerStatus | null;
    } = {},
  ) {
    super(message);
    this.status = status;
    this.needsConfirmation = flags.needsConfirmation ?? false;
    this.needsSocialMedia = flags.needsSocialMedia ?? false;
    this.needsOwnerProfile = flags.needsOwnerProfile ?? false;
    this.ownerStatus = flags.ownerStatus ?? null;
  }
}

export async function api<T>(path: string, options: RequestInit = {}): Promise<T> {
  const res = await fetch(path, {
    headers: { "Content-Type": "application/json" },
    credentials: "same-origin",
    ...options,
  });
  const data = await res.json().catch(() => ({}));
  if (!res.ok) {
    const flags = data as {
      needs_confirmation?: boolean;
      needs_social_media?: boolean;
      needs_owner_profile?: boolean;
      owner_status?: OwnerStatus;
    };
    const needsConfirmation = Boolean(flags.needs_confirmation);
    if (needsConfirmation) {
      // Central handling: any gated action prompts the user to confirm.
      toast.error("Confirma tu cuenta para continuar", {
        description: "Verifica tu correo antes de reservar o publicar.",
        action: { label: "Confirmar", onClick: () => navigate("/confirmar") },
      });
    }
    throw new ApiError(
      (data as { error?: string }).error ?? "Error de conexión con el servidor",
      res.status,
      {
        needsConfirmation,
        needsSocialMedia: Boolean(flags.needs_social_media),
        needsOwnerProfile: Boolean(flags.needs_owner_profile),
        ownerStatus: flags.owner_status ?? null,
      },
    );
  }
  return data as T;
}

export const post = <T>(path: string, body?: unknown) =>
  api<T>(path, { method: "POST", body: body === undefined ? undefined : JSON.stringify(body) });

export const put = <T>(path: string, body: unknown) =>
  api<T>(path, { method: "PUT", body: JSON.stringify(body) });

export const del = <T>(path: string) => api<T>(path, { method: "DELETE" });

// ---------------------------------------------------------------------------
// Password reset (auth.py). The first call answers the same whether or
// not the email has an account; the link it emails lands on /restablecer.
// ---------------------------------------------------------------------------

export const forgotPassword = (email: string) =>
  post<{ message: string }>("/api/auth/forgot-password", { email });

export const resetPassword = (token: string, password: string) =>
  post<{ ok: boolean }>("/api/auth/reset-password", { token, password });

// ---------------------------------------------------------------------------
// API types (mirroring app.py's entry_to_json / request_to_json / auth._me_json)
// ---------------------------------------------------------------------------

/** Owner onboarding/review state. See models.OwnerProfile for the meanings. */
export type OwnerStatus = "draft" | "pending" | "verified" | "rejected";

export const SOCIAL_PLATFORMS = ["instagram", "linkedin", "x"] as const;
export type SocialPlatform = (typeof SOCIAL_PLATFORMS)[number];

/**
 * One kind of account for everyone: anyone can rent. `owner` is null until
 * the user starts owner onboarding (POST /api/auth/owner-profile).
 */
export interface Me {
  id: string;
  name: string;
  email: string;
  location: string;
  social_media: Record<string, string>;
  confirmed: boolean;
  preferences: Preferences | null;
  owner: { status: OwnerStatus } | null;
  demo_confirmation_code?: string;
}

export interface Preferences {
  price_min?: number | null;
  price_max?: number | null;
  capacity_bucket?: string | null;
  preferred_stadiums?: string[];
  preferred_teams?: string[];
}

export interface Stadium {
  id: string;
  name: string;
  city: string;
  latitude: number;
  longitude: number;
}

export interface StadiumEvent {
  date: string;
  event: string;
}

export interface FeedEntry {
  listing_id: string;
  date: string;
  price: number;
  capacity: number;
  description: string;
  box_id: string;
  owner_id: string;
  box_description: string;
  box_location: string;
  stadium_id: string;
  stadium_name: string;
  stadium_city: string;
  rating: number | null;
  review_count: number;
  fair_value?: number;
  discount?: number;
  charge_now: number;
  payment_mode: "reservation" | "full";
}

export interface RentRequest {
  id: string;
  box_id: string;
  renter_id: string;
  date: string;
  price: number;
  status: "pending" | "accepted" | "rejected" | "reserved" | "paid" | "completed" | "cancelled";
  reject_reason: string | null;
  message: string;
  event_type: string | null;
  company: string | null;
  expected_guests: number | null;
  max_guests: number | null;
  needs_catering: boolean | null;
  payment: PaymentRecord | null;
  instructions: string | null;
  survey: Record<string, unknown> | null;
  /** Accepted requests only: what "pay now" charges (see payments.plan_for). */
  payment_plan: PaymentPlan | null;
  /** What cancelling right now would refund; null when nothing to cancel. */
  cancellation: CancellationPreview | null;
}

export interface PaymentPlan {
  mode: "reservation" | "full";
  charge_now: number;
  reservation_fee: number;
  balance: number;
  balance_due_at: string | null;
  balance_deadline: string | null;
  deposit: number;
}

export interface CancellationPreview {
  refund: number;
  kept: number;
  rule: "early" | "late" | "last_minute" | "owner_cancelled";
  text: string;
}

/** The money ledger kept on a request (see booking_engine.start_checkout). */
export interface PaymentRecord {
  provider?: string;
  price?: number;
  reservation_fee?: number;
  balance?: number;
  balance_due_at?: string | null;
  balance_deadline?: string | null;
  balance_status?: "scheduled" | "action_required" | "paid" | "not_applicable" | "cancelled" | string;
  balance_failure?: string;
  /** Accepted requests: pay before this (ISO) or the acceptance expires. */
  pay_by?: string;
  penalty_owed?: number;
  paid_total?: number;
  refunded_total?: number;
  kept_total?: number;
  deposit?: {
    amount: number;
    status: "pending" | "authorized" | "released" | "captured" | "failed" | "not_required" | string;
    captured_amount?: number;
    claim_reason?: string;
    claim_evidence?: string[];
    claim_status?: "open" | "disputed" | string;
    respond_by?: string;
    renter_response?: string;
  };
  cancellation?: { by: "renter" | "owner" | "system"; rule: string; reason: string; at: string };
  paid_at?: string;
}

/** POST /api/requests/<id>/checkout: url is null when payment is simulated. */
export interface CheckoutStart {
  url: string | null;
  request: RentRequest;
}

export interface BoxListing {
  listing_id: string;
  box_id: string;
  stadium_id: string;
  date: string;
  price: number;
  capacity: number;
  location_in_stadium: string;
  description: string;
  is_private: boolean;
}

export interface BoxRequest {
  request_id: string;
  box_id: string;
  renter_id: string;
  renter_name: string;
  date: string;
  message: string;
  event_type: string | null;
  company: string | null;
  expected_guests: number | null;
  max_guests: number | null;
  needs_catering: boolean | null;
  status: string;
  reject_reason?: string | null;
  requested_at?: string;
  renter_history: Array<{
    request_id: string;
    box_id: string;
    date: string;
    price: number;
    status: string;
  }>;
}

export interface BookingRecord {
  box_id: string;
  stadium_id: string;
  date: string;
  price_rented: number;
  price_owner_received: number;
  renter_name: string;
  location_in_stadium: string;
  event_description: string;
}

export interface Box {
  id: string;
  owner_id: string;
  stadium_id: string;
  capacity: number;
  location_in_stadium: string;
  description: string;
  available_dates: BoxListing[];
  requested_dates: Record<string, BoxRequest[]>;
  booking_history: BookingRecord[];
}
