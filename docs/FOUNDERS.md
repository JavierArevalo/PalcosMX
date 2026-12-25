# PalcosMX — Founders Status & Strategy

For Javier and Mauricio. As of December 25, 2026. Everything here, including
the parts that aren't good news — see "What to be aware of" — belongs in
this document, not the investor-facing one (`docs/INVESTORS.md`).

## Current status

- Live at [palcosmx.com](https://palcosmx.com): real accounts, real
  listings, real booking lifecycle (request → accept → pay → instructions
  → post-visit review). Hosted on Render (own billing-isolated account),
  Neon Postgres, Cloudflare-managed DNS.
- `JavierArevalo/PalcosMX` is now the single shared repo (private).
  Mauricio's independent 65-commit fork was merged in after a verified
  dry-run migration and a full passing test suite.
- All 13 points of real tester feedback (from Marcela, across two rounds)
  are resolved — sort/date-picker bugs, stadium list, preferences flow,
  guest-capacity validation, confirmation messaging, and more. One point
  (a work email's confirmation code not arriving) is an inherent corporate
  spam-filter limitation, not a code bug.
- Ran a 110-persona consumer-panel simulation (100 renters, 10 owners) to
  pressure-test the pitch and pricing before wider rollout. Every
  actionable finding has shipped: payment/deposit policy visibility,
  owner-onboarding reassurance (commission, free listing, damage deposit),
  concert venues added to the catalogue, "pay today" pricing shown instead
  of the full total, a trust badge for boxes with no reviews yet, a
  WhatsApp chip-in link for group payments, and a full invite-only
  private-listing feature (an owner can share a direct link with a renter
  they already know, bypassing public discovery).
- Background jobs (notifications, payment deadlines) run via a GitHub
  Actions workflow every 30 minutes — Render has no free cron tier.
- Stripe integration is fully built in code (Checkout, escrow-style
  deposit hold/release, refunds, disputes) but **not yet configured with
  live keys on this deployment** — the app is still running the simulated
  / self-reported payment fallback in production.

## Open items — high priority

- Configure `STRIPE_SECRET_KEY` / `STRIPE_WEBHOOK_SECRET` on the live
  deployment. The code works; it's just not switched on. Real money isn't
  moving yet.
- Stripe Connect onboarding for owner payouts — each owner's share is
  already tracked (`payment.owner_share`, `payout_status`) but there's no
  automated transfer yet.
- Execute the outreach roadmap (`docs/OUTREACH_ROADMAP.md`) — contacts are
  identified and sequenced, nothing has been sent yet.

## Open items — low priority (not urgent)

- Full multi-payer group payment-splitting. The cheap version (a WhatsApp
  "chip in" link, no real splitting) already shipped; the real version
  needs a "who owes what" data model and multiple Stripe charges per
  booking.
- Co-owner revenue-split support for family/shared boxes — came up once in
  the simulation, not worth building for a single case yet.
- Drop the legacy `role` column on `users` once a rollback to the previous
  deployment is no longer a concern.
- Delete the old suspended Render account (billing-isolated migration is
  already complete; this is just cleanup).
- Test real notification-email deliverability with actual (non-demo) users
  at small scale.

## Initial strategy

- Two-sided marketplace: palco owners (supply) monetizing idle suite dates,
  general-public renters (demand) booking a one-time premium experience
  without season-ticket commitment.
- Go-to-market priority: organized owner groups (associations, law firms
  with existing owner clients) over one-by-one individual outreach — far
  higher leverage per conversation.
- Outreach sequencing (full detail in `docs/OUTREACH_ROADMAP.md`):
  associations first → legal referral partners in parallel → B2B
  real-estate channel partners once there's signal → individual named
  owners only through the above, never cold → informal/organic channels
  opportunistically, no fixed timeline.
- Deliberately not approaching competitors as prospects this round — see
  "Competition" below.

## Contacts (summary — full list in `docs/OUTREACH_ROADMAP.md`)

- **AMTPP** (Asociación Mexicana de Titulares de Palcos y Plateas) —
  afiliaciones@amtpp.com, +52 55 3566 6959. Represents up to ~50% of
  Estadio Azteca/Banorte box & platea holders. Led by Manuel Negrete
  (president) and Roberto Ruano (secretary/spokesperson).
- **Coello Trejo y Asociados** — law firm representing palco owners in
  active litigation against Estadio Banorte. Referral-partner candidate,
  not a prospect itself.
- **Integra 360** — Pachuca real estate agency with active palco listings.
  contacto@integra360.com.mx.
- Named individual owners (Miguel Alessio, Guillermo Torres) have no public
  contact info — reachable only through the association above.

## Competition

- **Oasis App** (oasisapp.mx) is the dominant incumbent: 750+ affiliated
  palcos across 70 venues in Mexico (plus Austin and Las Vegas), 1,700+
  rentals since 2021, 60,000+ verified users, partnerships with Liga MX,
  LMB, and LMP teams. The single most important fact to internalize: **we
  are not first movers in this market.**
- **Stadibox** (stadibox.com) — smaller operator (1–10 employees per
  ZoomInfo), also sells event tickets.
- **Renta un Palco** and **Palcos Azteca** — smaller, single-stadium-focused
  operators (Azteca, Jalisco).
- Implication: the pitch to both owners and renters needs to be "better
  terms / a different model," not "nobody else does this." Our actual
  current footprint (one demo-scale Render deployment, ~21 stadiums in the
  catalogue, no real owners onboarded yet) is far behind Oasis App's scale.

## What to be aware of

- **Real payments are not live.** Don't present PalcosMX as fully
  transacting real money externally until Stripe is configured — see "Open
  items — high priority."
- **The palco-ownership legal landscape is genuinely contentious right
  now**: AMTPP is mid-lawsuit against FIFA/Ollamani over World Cup 2026
  access, and a separate owner group at Estadio León is fighting Grupo
  Pachuca over a forced stadium relocation. This is good timing for owners
  wanting new monetization options, but it's also a reminder that
  box/platea ownership rights in Mexico can be legally murky — avoid
  overpromising anything contractual to owners before understanding their
  specific situation.
- **A large informal resale/rental market already exists** — active
  WhatsApp and Facebook groups, with brokers reportedly taking commissions
  as high as 500,000 pesos on a single deal. This validates real demand and
  willingness to pay, but it also means trust habits and existing
  intermediary relationships are already entrenched; new owners may be
  loyal to an existing informal channel (this was a real objection in the
  consumer-panel simulation).
- **The consumer-panel simulation's numbers are optimistic by design** — an
  AI panel is structurally biased toward agreement. Treat its ~24% renter
  buy rate and ~40% owner buy rate as a ceiling, not a forecast. Real
  cold-outreach conversion is very likely lower until there's real social
  proof (reviews, completed bookings) to point to.
