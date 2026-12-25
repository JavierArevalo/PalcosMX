# Status — updated 2026-12-25

The living record of where PalcosMX stands. Every session ends by updating
this file: what landed, what is open, what the owner must do. Start from
`main`; read `CLAUDE.md` first.

## Current status (this fork — read this first)

- Live at [palcosmx.com](https://palcosmx.com), on Render (its own
  billing-isolated account), Neon Postgres (a separate project from
  Mauricio's), Cloudflare-managed DNS. Full detail in `CLAUDE.md`'s
  "Infrastructure" section.
- `JavierArevalo/PalcosMX` is the single shared repo (private) going
  forward. Mauricio's independent 65-commit fork was merged in after a
  verified migration dry-run and a full passing test suite.
- Commits carry `Co-Authored-By: Claude` trailers — this **overrides** the
  historical "no AI attribution" rule further down this file and in the old
  `HANDOFF.md` convention list, per Javier's standing instruction.
- Background jobs (`runner.py`) run via a GitHub Actions workflow every 30
  minutes — not Render Cron (no free tier) and not Vercel Cron (this fork
  isn't on Vercel).
- All 13 points of real tester feedback (from Marcela, across two rounds)
  are resolved — see the README's "Latest updates" for the short version,
  `docs/FOUNDERS.md` for the full picture.
- Ran a 110-persona consumer-panel simulation (100 renters, 10 owners) and
  shipped every actionable finding: payment/deposit policy visibility,
  owner-onboarding reassurance, concert venues added to the catalogue
  (`stadiums.py`/`events.py`), "pay today" pricing (`charge_now`/
  `payment_mode` on feed entries), a trust badge for boxes with no reviews
  yet, a WhatsApp chip-in payment link, and a full invite-only
  private-listing feature (`is_private` on `Listing`, migration
  `74a7f61f5f44`, `GET /api/listings/<id>`, `/palco/<listing_id>`).
- Researched Mexico's real palco-owner landscape (associations, law firms,
  competitors, the informal resale market) and built a phased outreach
  plan — see `docs/OUTREACH_ROADMAP.md`.
- New founder-facing docs: `docs/FOUNDERS.md` (full status, strategy, and
  risks) and `docs/INVESTORS.md` (strengths and opportunity only, by
  design — cautions belong in `FOUNDERS.md`, not there).

### Open — high priority

- Configure live `STRIPE_SECRET_KEY` / `STRIPE_WEBHOOK_SECRET` on the
  Render deployment. The code works end to end; it's just not switched on
  — real payments aren't moving yet.
- Stripe Connect onboarding for owner payouts (`payment.owner_share` is
  only recorded, never transferred).
- Execute `docs/OUTREACH_ROADMAP.md` — contacts are identified and
  sequenced, nothing has been sent yet.

### Open — low priority

- Full multi-payer group payment-splitting (the cheap WhatsApp chip-in
  version already shipped instead).
- Co-owner revenue-split support for shared/family boxes.
- Drop the legacy `users.role` column.
- Delete the old suspended Render account.
- Test real notification-email deliverability with actual (non-demo) users
  at small scale.

---

> **Note:** everything below this point — the Vercel project, that Neon
> project, the old `palcos-mx.com` domain, that Stripe account — describes
> Mauricio's own independent deployment at the time his `main` was merged
> into this fork (through 2026-11-09). Kept as a historical record of the
> code's origin, not this fork's current status — see "Current status"
> above for that.

## Done today (all on main)

1. Single account: no owner/renter types. `OwnerProfile` status
   `draft → pending → verified | rejected`; only `verified` publishes.
   Approve: `uv run python scripts/approve_owner.py <email>`. `users.role`
   column kept, unused. ADR 0001.
2. Stripe escrow: `payments.py` owns rules and Stripe calls; simulated
   without `STRIPE_SECRET_KEY`. >7 days out: 20% fee now, balance charged
   7 days before by `runner.py`; ≤7 days: full price. 20% deposit hold
   placed 2 days before the event. Cancellation: renter loses fee (>7 d),
   50% (≤7 d), all (≤48 h); owner cancel refunds all. ADR 0002.
3. Auth hardening (PR 2): rate limits, hashed codes, CSRF, headers,
   passwords 8–128.
4. Hardening branch `feature/payments-hardening` (see its PR): stranded
   payments refunded, no double balance charge, acceptance expires if
   unpaid (48 h / 24 h), late-cancel penalty on unpaid balances, event
   cutoffs in Mexico City, deposit held 2 days before event, cron
   endpoint, disputes recorded, claim evidence + renter response.

5. Tester feedback (2026-11-09, all on main): guest counts capped at
   capacity, request confirmation panel, confirmation-code screen copy,
   sorting on every feed, stadium catalogue (`stadiums.py`), demo listings
   kept upcoming, capacity buckets 1-10/11-20/21-40/41+, catering reworded,
   preferences reordered, guided browsing (stadium → date → suite), event
   calendar (`events.py`) suggesting events on publish.
6. Password reset by email (branch `feat/password-reset`, PR open): "¿Olvidaste
   tu contraseña?" on `/acceso`, link to `/restablecer?token=...`, hashed
   single-use tokens (`PasswordResetToken`, migration `fa81bcbe6e67`), 60 min
   expiry, throttled per email and IP. Needs `RESEND_API_KEY` to deliver.

## Run

```bash
uv sync && cd frontend && npm install && npm run build && cd ..
uv run python app.py        # :5050
uv run pytest               # isolated temp SQLite, no Stripe
```

Env: see `.env.example`. Never commit `.env`.

## Infra

- Vercel `palcos-mx`, prod deploys from `main` to https://palcos-mx.com. Previews behind Vercel auth.
- Neon `palcos-mx` (`aged-waterfall-09361359`); prod = branch `main`.
- A branch with a migration needs a branch-scoped Preview
  `PALCOS_DATABASE_URL` before push: push branch name at a migration-free
  commit, add the variable, then push the real commits.
- Set `CRON_SECRET` in Vercel for `/api/cron/run`. Production has no Stripe
  key (simulated); roll the sandbox key, it was shared in chat.
- Never push to remote `javier`.

## Rules

Branch before editing. Small verified commits. No AI attribution. No
secrets in code or logs. Spanish UI. Engine methods flush, never commit.

## Versions

- **v1.0** = tag `v1.0` on `main` (2026-11-12): the platform as tested with
  the first user, including the launch-test polish and password reset.
  `git checkout v1.0` brings it back.
- **v1.1** = everything built from the first-user feedback
  (`docs/feedback/2026-11-10-prueba-primer-usuario.pdf` and the shared doc).
  Tag `v1.1` on `main` when that round ships.

## Production readiness (2026-11-09, evening)

Live site: https://palcos-mx.com (bought 2026-11-09 through Vercel; www
redirects; `palcos-mx.vercel.app` still works). All nine production
variables are set in Vercel: database, session key, `RESEND_API_KEY`,
`RESEND_FROM_EMAIL` (`Palcos <hola@palcos-mx.com>`, domain verified in
Resend via Vercel DNS), `APP_BASE_URL`, `CRON_SECRET`, `PALCOS_ADMIN_EMAIL`
and `STRIPE_SECRET_KEY` (sandbox key of the Stripe account "PalcosMX",
`acct_1UYlw2GocxG4xRDI`; live key pending business verification).

End-to-end test run by the owner on production the same evening, all
green: signup → confirmation email in seconds → owner profile → approval
(SQL in Neon, same effect as `scripts/approve_owner.py`) → palco and date
published → second account requests (social handle required) → owner
accepts → "aceptada" email with the 48 h deadline → Stripe Checkout
(sandbox, 20 % reservation fee) → "reservación confirmada" email → booking
RESERVADA with the balance scheduled 7 days before the event.

Payouts to owners are still manual (no Stripe Connect). Preview's
`STRIPE_SECRET_KEY` still holds the old personal-account key; replace it
with the PalcosMX one.

First real booking path: the owner (Roberto) signs up, activates the owner
profile, gets approved, publishes dates; the contact books that palco, not
a demo one. Approval today: `UPDATE owner_profiles SET status='verified'
WHERE user_id=(SELECT id FROM users WHERE email='…')` in the Neon SQL
editor for branch `main`, or `scripts/approve_owner.py` with the
production `PALCOS_DATABASE_URL`.

### Noted during the test (small, not blocking)

- The "Acceso anticipado / Regístrate" block shows on every page even
  for signed-in users; hide it when there is a session.
- While an owner profile is under review, the availability form is shown
  although publishing is refused; show only the notice.
- A new rent request only reaches the owner through the daily runner;
  send that email immediately on creation.
- Emails say "el palco (Eggman Land)" (location, not the palco name) and
  ISO dates (`2026-11-19`); use the palco name and "19 de noviembre".
- Stripe Checkout offers the buyer's local currency (Adaptive Pricing);
  disable it in Stripe if only MXN should ever show.
- CARTO basemaps now require an API key; the map uses Esri's dark canvas
  (no key, attribution shown). Marker/tile alignment verified numerically.

### In flight / proposed

- Password reset by email: merged to `main` 2026-11-09 (merge 5444402),
  migration `fa81bcbe6e67` applied on deploy; `/api/auth/forgot-password`
  and `/restablecer` verified live. Remote branch `feat/password-reset`
  still needs deleting on GitHub.
- Bulk publishing of dates from the stadium calendar (proposed card).
- Load the current Liga MX season into `events.py` for all 19 stadiums;
  later a sports-data API via the daily runner.

## Open

- Owner payouts (Stripe Connect), `payment.owner_share` is only recorded.
- Payment ledger table (other agent, branch `fix/launch-blockers`).
- Drop `users.role`.
- One payments test's fixture setup occasionally stalls for minutes
  (`tests/test_payments.py::test_renter_cancelling_inside_the_window`,
  seen twice on Windows); the suite still passes. Investigate SQLite
  locking between the request session and the throttle connection.
