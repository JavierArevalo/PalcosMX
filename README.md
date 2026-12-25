# Palcos

## Latest updates

**Done:**
- Resolved all 13 tester feedback points from Marcela, across two rounds (sort/date-picker bugs, stadium list, preferences flow, guest-capacity validation, confirmation messaging, and more)
- Ran a 110-persona consumer-panel simulation (100 renters + 10 box owners) to pressure-test the pitch before real users see it
- Shipped every actionable fix the simulation surfaced: payment/deposit policy visibility, owner-onboarding reassurance, concert venues, "pay today" pricing, a new-listing trust badge, a group chip-in payment link, and a full invite-only private-listing feature
- Researched Mexico's real palco-owner landscape (associations, law firms, competitors, informal resale market) and built a phased outreach roadmap

**Open items:**
- **(High priority)** Configure live Stripe keys — real payments aren't moving yet, still running the simulated fallback
- Stripe Connect for owner payouts — each owner's share is tracked but not yet paid out automatically
- Execute the outreach roadmap — first real contact with AMTPP and the other tiers
- **(Low priority)** Full group payment-splitting (multi-payer) — the cheap WhatsApp chip-in version already shipped instead
- **(Low priority)** Delete the old suspended Render account

A working prototype of the private-box rental marketplace from the technical
roadmap: owners list a suite for a specific game date, renters request it,
the owner accepts or declines, payment (simulated) moves the booking to
confirmed, and both sides get instructions / a post-visit survey.

Accounts, boxes, listings and bookings persist to Postgres (Neon), the site
has real login + onboarding (roadmap Screens 1–3) plus a live rent-request
notification pipeline (Resend), and the UI is a React + Tailwind single-page
app in Spanish ("Cinematic Dark Luxury" design, adopted from the Manus demo
with Base44 touches). **Live at [palcosmx.com](https://palcosmx.com).**

## Next steps

- [ ] **(Low priority)** Delete the old `palcos` Render service / account —
  retired after migrating to a separate, billing-isolated Render account
  and cutting `palcosmx.com` over to it. Currently just sitting suspended,
  not costing anything, but worth cleaning up eventually.
- [ ] **(Low priority)** Real group payment-splitting — each guest pays
  their own share directly, rather than one organizer's card covering the
  whole charge. Needs a "who owes what" data model, multiple Stripe
  charges per booking instead of one, and a reworked `refund_for` that
  handles several payers. The cheap version shipped instead: an accepted
  request has a "Compartir con tu grupo" button that opens a pre-filled
  WhatsApp message with the per-person share — no in-app splitting, just
  a nudge for the organizer to collect from friends the way they already
  do by hand (`RenterDashboard.tsx`).
- [ ] Test and send real notification emails to actual renters/owners (not
  just the demo accounts) to confirm deliverability at small scale.
- [ ] A tester's work-email confirmation code never arrived, almost
  certainly their employer's corporate spam gateway (Mimecast/Proofpoint/
  Defender-style sender-reputation filtering of an unfamiliar domain), not
  a code-side bug — SPF/DKIM/DMARC on `palcosmx.com` are correctly
  configured and the UI already prompts to check spam / resend. The only
  real fix is the recipient's IT allowlisting the sending domain, which is
  outside this app's control; no action planned unless it recurs at scale.
- [x] Renter → owner account upgrade path — done: there is one kind of
  account, and owning suites is a capability added through an owner profile
  (see "Single account model" below).
- [ ] Drop the legacy `role` column on `users`. Nothing reads it anymore;
  it's kept so a rollback to the previous deployment still works.
- [x] Real payment confirmation mechanism — done with Stripe Checkout (see
  "Payments"). With `STRIPE_SECRET_KEY` set, a booking is locked only after
  Stripe confirms the charge; the self-reported "Marcar Pago Completado"
  click only exists as the fallback when Stripe isn't configured.
- [ ] **(High priority)** Set `STRIPE_SECRET_KEY`/`STRIPE_WEBHOOK_SECRET` on
  this deployment specifically — the code above exists and works, but this
  Render deployment has no Stripe key configured yet, so it's still running
  the self-reported fallback. Real money won't move until this is done.
- [x] Deposit lifecycle — held once the price is fully paid (always inside
  the 7-day window, so it never lapses), released by the runner after the
  event or claimed by the owner. See "Payments".
- [ ] Owner payouts — the owner's share is recorded as held on each paid
  request (`payment.owner_share`, `payout_status`); paying it out needs
  Stripe Connect onboarding and a transfer after the event.
- [x] Disputes — recorded from the Stripe webhook, payout frozen, admin
  alerted; the booking decision stays manual.

## Single account model

There is one kind of account. Everyone can browse, request and book palcos;
owning palcos is a capability added to the same account through an **owner
profile** ("Publica tu palco" in the navbar or landing page, which opens
`/publicar`). The profile has a status:

| Status | Meaning |
|---|---|
| `draft` | Onboarding started |
| `pending` | First palco registered, awaiting review |
| `verified` | May publish listings |
| `rejected` | May not register or publish |

Any confirmed account with a profile that isn't `rejected` can register
palcos; only `verified` owners can publish dates. Nobody can request their
own palco. A social account is required at the first rent request (not at
signup) so owners can vet renters; the request dialog asks for one inline.

Approval is a manual command, run locally or against a Neon branch (never
against production unless asked), using the same `PALCOS_DATABASE_URL` as
the app:

```powershell
uv run python scripts/approve_owner.py <email>              # verified
uv run python scripts/approve_owner.py <email> --reject     # rejected
uv run python scripts/approve_owner.py <email> --show       # inspect
```

The status is read from the database on every request, so a decision takes
effect on the user's next click. See `docs/adr/0001-single-account-model.md`
for why and `GLOSSARY.md` for the vocabulary.

## Catalogue, events and browsing

- **Stadiums** come from a curated list in `stadiums.py`; `ensure_stadiums()`
  adds missing ones on every start, so production gets new venues without
  a migration. Owners can't create stadiums.
- **Events** per stadium live in `events.py`, a hand-maintained calendar.
  `GET /api/stadiums/<id>/events` returns the upcoming ones; publishing a
  date suggests the event and fills it in when the owner leaves it blank.
  Update the calendar when the schedule is published.
- **Demo listings** (palcos tagged `is_seed_data`) are moved forward in
  whole weeks on start when their dates have passed, so the site is never
  empty. Real owners' listings are never touched.
- **Explorar** opens in a guided view: stadium → date → suites. The flat list
  (with feed modes and date/price/capacity sorting) and the map remain.
- **Requests** refuse guest counts above the palco's capacity, stay open
  with a confirmation panel once sent, and treat catering as "ask the owner
  for options", not a PalcosMX service.
- **Private (invite-only) listings**: an owner can mark a listing private
  when publishing a date (`BoxCard.tsx` / `OnboardingAvailabilityStep.tsx`).
  It never appears in any feed or `/explorar` — `available_boxes()` excludes
  it outright — but it gets its own direct link (`/palco/<listing_id>`,
  copied to the clipboard automatically when created) that a renter can
  open, view, and request through like any other listing. For an owner who
  already has their own renter lined up and just wants the platform's
  payment/escrow/damage-deposit protection without public discovery. No
  invite code beyond the link itself — same access model as every other id
  in this app.

## Payments

PalcosMX is the escrow: every charge lands in the platform's Stripe balance
and owners are paid out later (Stripe Connect, not built yet). Renters pay
through [Stripe Checkout](https://stripe.com/docs/payments/checkout) (hosted
page, MXN); the API verifies each session with Stripe before anything
changes, and `POST /api/stripe/webhook` (`checkout.session.completed`)
repeats the confirmation for renters who close the tab. The rules live in
`payments.py` and `docs/adr/0002-escrow-and-payment-schedule.md`:

| Situation | What happens |
|---|---|
| Event more than 7 days away | 20% **reservation fee** now; the **balance** is charged to the saved card by `runner.py` 7 days before the event. Declined card → 3 days to pay the balance by card in Mis Reservas, then the booking is cancelled and the fee kept. |
| Event within 7 days | Full price now. |
| Accepted, not yet paid | The renter has 48 h to pay (24 h inside the 7-day window); then the acceptance expires and the owner can accept someone else. |
| Price fully paid | A 20% **deposit** is held (uncaptured) on the card 2 days before the event, released by the runner 2 days after unless the owner claims part of it from Solicitudes with evidence; the renter gets 72 h to respond. |
| Renter cancels | More than 7 days before: fee kept. Inside 7 days: 50% of the price kept. Inside 48 h: no refund. If less than that was paid, the difference is charged to the saved card. Deposit always released. |
| Owner cancels | Everything refunded, deposit released, the date is freed (not republished). |

| Variable | Effect |
|---|---|
| `STRIPE_SECRET_KEY` | Test-mode `sk_test_…` enables Stripe. Unset → payment is simulated (self-reported click), as before. |
| `STRIPE_WEBHOOK_SECRET` | Signing secret of a webhook endpoint pointed at `/api/stripe/webhook`. Optional; the return URL already confirms. |
| `APP_BASE_URL` | Where Stripe sends the renter back (`/mis-reservas?checkout=…`). |
| `CRON_SECRET` | Bearer Vercel Cron sends to `GET /api/cron/run`, the daily runner pass (`vercel.json`). Required for the job to run. |
| `PALCOS_ADMIN_EMAIL` | Receives chargeback alerts and disputed deposit claims. |

Test cards: `4242 4242 4242 4242` succeeds, `4000 0000 0000 3220` triggers
3D Secure, any future expiry / any CVC. No real payouts to owners yet: the
whole amount lands on the platform's Stripe account (see "Next steps").

## Owner demo accounts

Three seeded demo owners exist for testing (one per stadium), each a regular
account with an already-`verified` owner profile. Passwords
aren't listed here since this repo is public — ask Javier for the shared
demo password.

| Owner | Stadium | Email |
|---|---|---|
| Sofía Torres | Estadio Azteca | `javiarevalo9@gmail.com` |
| Ricardo Elizondo | Estadio de Monterrey | `javiarevalo9+ricardo@gmail.com` |
| Mariana Ochoa | Estadio Jalisco | `javiarevalo9+mariana@gmail.com` |

These all land in the same inbox via Gmail's `+tag` addressing — useful for
testing since a real notification email actually arrives when a request
comes in against any of their boxes. Note: a **fresh** database seeded from
scratch (see `seed()` in `app.py`) creates these three accounts with their
original placeholder emails (`sofia@example.com`, etc.) instead — the real
addresses above were assigned manually on the shared Neon database used by
both local dev and the live deployment.

## Authentication security

- Sessions use signed cookies that are `HttpOnly`, `SameSite=Lax`, and `Secure`
  once deployed. Deployed apps refuse to start without a private
  `PALCOS_SECRET_KEY` of at least 32 characters.
- Cross-site writes are rejected (`security.py`).
- Login, signup, confirmation, resend and password reset are rate limited in
  the database, so limits hold across serverless instances (`throttle.py`,
  rules in `auth.py`).
- Forgot password: `POST /api/auth/forgot-password` answers the same whether
  or not the email has an account and, when it does, emails a link to
  `/restablecer?token=...`. Only the token's SHA-256 is stored
  (`PasswordResetToken`); it expires after 60 minutes, works once, and a new
  request replaces the previous link. `POST /api/auth/reset-password` sets
  the new password and clears the account's login lockout. Without
  `RESEND_API_KEY` the link is printed to the server log instead of sent.
- Confirmation codes are hashed and expire after 15 minutes. Production never
  returns a code, so **production signups need `RESEND_API_KEY`**. Local dev and
  previews show the code on screen when no key is set.

Run the tests with `uv run pytest`.

## What changed most recently

- **Private (invite-only) listings**, end to end — see "Catalogue, events
  and browsing" above. New `is_private` column on `Listing` (migration
  `74a7f61f5f44`, verified against a database with existing rows before
  landing), `available_boxes()` excludes them, a new
  `GET /api/listings/<id>` reaches one directly, and `/palco/:id`
  (`PrivateListing.tsx`) is the renter-facing landing page — reuses
  `ListingCard`/`RequestDialog` unchanged, no new frontend types needed.

- **Triaged a second round of tester feedback (7 points, in Spanish).** Six
  were already fixed by Mauricio's prior work: preferences now ask about
  stadiums/teams before price, capacity buckets match real palco sizes
  (8–40, not up to 100), catering is explicitly framed as owner-arranged
  rather than a PalcosMX service, guest counts above a palco's capacity are
  refused both client- and server-side (with a regression test for the
  exact 50-vs-55 scenario reported), the explore page defaults to a guided
  stadium → date → suite flow instead of one flat grid, and submitting a
  request now shows a persistent "¡Solicitud enviada!" confirmation instead
  of just closing the dialog. One was real, now fixed: "Estadios
  preferidos" in `/preferencias` listed the full 19-stadium catalogue
  regardless of whether any owner had actually listed a palco there —
  confusing to pick from, same root cause as the capacity-bucket mismatch.
  Now filtered to stadiums with real availability, reusing the same filter
  `GuidedBrowse.tsx` already applied for the same reason.
- **Triaged initial user feedback (6 points, in Spanish) against the live
  site.** Four were already fixed by Mauricio's prior work (confirmation-code
  UX copy + spam-folder hint, full stadium list in the onboarding dropdown,
  event-name auto-suggestion from date+stadium, and the single-account model
  already solving "need two accounts with the same email" — see "Single
  account model"). Two were real, now fixed: `Explore.tsx` was silently
  ignoring an explicit sort choice whenever "Mejores Ofertas" mode was active
  with no stadium filter; and the native `<input type="date">` was rejecting
  typed dates that didn't match the browser/OS locale's expected format
  ("Valor no Válido") — replaced with a calendar-only `DatePicker` (new
  `ui/date-picker.tsx`, `ui/calendar.tsx`, `ui/popover.tsx`) everywhere an
  owner enters a listing date, removing the typed-input path entirely. One
  point (a work email's confirmation code not arriving) is a corporate
  spam-filter/gateway decision on the recipient's side, not something fixable
  here — see the "Next steps" note below.
- **Moved to a dedicated Render account, live on the real domain.** The web
  service now runs on its own Render account (separate from an unrelated
  project whose billing issue had been suspending this one too) and
  `palcosmx.com` is cut over to it directly — verified domain, valid SSL,
  Cloudflare proxied. The repo is also now private, with Mauricio's 65
  commits merged in beforehand (see git history) and this repo established
  as the single shared one going forward.
- **Competing requests are only rejected at payment time, not at accept
  time.** Accepting a request no longer mass-rejects every other pending
  request for that box/date — they stay available as backups. If the
  owner accepts a *different* (secondary) request later because the first
  never paid, that stale acceptance is superseded/rejected then. Every
  remaining pending/accepted request only gets auto-rejected once someone
  actually marks payment complete (`process_payment`) — that's the point
  the date is truly locked in. The renter's "Marcar Pago Completado"
  button (`/mis-reservas`) is what triggers this, since there's no real
  payment gateway yet.
- **Renters get emailed on accept/reject** — previously only the owner-side
  notifications existed; accepting/rejecting a request now emails the
  renter too (accepted → go pay; rejected → reason if given, plus a link
  to explore other boxes). Sent inline from `accept_booking`/
  `reject_booking` in `booking_engine.py`, not `runner.py` — same
  immediate-action reasoning as the confirmation-code email. This also
  covers the case where accepting one request auto-rejects competing
  ones for the same box/date — those renters get the rejection email too.
- **Rent requests now collect event details**, not just a free-text
  comment: occasion, affiliated company (optional), expected/max guest
  counts, and whether the renter needs catering or provides their own.
  Stored on both `RentRequest` and its owner-facing `BoxRequest` mirror,
  validated server-side (all required except company; max guests can't be
  below expected), and included in the new-request notification email.
- **Signup confirmation codes are real email now**, not shown on screen —
  sent inline (synchronously, not via `runner.py`) so the code arrives
  immediately. Falls back to the old on-screen/console behavior only when
  `RESEND_API_KEY` isn't configured (local dev).
- **Connected to a real database** — Neon Postgres, via `PALCOS_DATABASE_URL`
  (falls back to local SQLite if unset). Schema managed by Alembic
  migrations, auto-upgraded on startup.
- **`is_seed_data` flag** on `Stadium`/`PrivateBox`/`User` so demo data stays
  distinguishable from real onboarded data in the same tables, rather than
  needing separate tables.
- **Rent-request notification pipeline** (`notifications.py` + `runner.py`):
  a new request emails the owner immediately; if unanswered by the response
  deadline (3 days after the request, or 7 days before the event date,
  whichever is sooner) the owner gets a reminder; still no response 12 hours
  after that and the request auto-rejects, with the renter notified so they
  can look elsewhere. `runner.py` is a standalone job, deliberately decoupled
  from the web process — see "Tech stack" below for how it's scheduled.
- **Real transactional email via Resend**, sending from a verified custom
  domain (`palcosmx.com`, SPF/DKIM/DMARC configured through Cloudflare DNS,
  since that's where the domain is registered) — can email any real
  recipient, not just a sandboxed test address.
- **Deployed to production on Render** — a web service (Docker + gunicorn),
  defined in `render.yaml` as a Blueprint.
- **`runner.py` runs via GitHub Actions on a 30-minute schedule**
  (`.github/workflows/runner.yml`), not a Render Cron Job — Render Cron
  Jobs have no free tier at all, while Actions is free at this cadence on
  this (private) repo. 30 minutes is the worst-case delay before an owner
  is emailed about a new request, a reminder fires, or a payment/deposit
  rule runs — acceptable for this app's actual traffic.
- **Owner onboarding rebuilt**: register a box → publish availability → a
  choice screen (add another box / connect payment / go to dashboard).
  Reachable directly from the landing page / navbar ("Para Propietarios"),
  not just as a post-signup redirect.
- **`/solicitudes`** — a dedicated page for owners to review and
  accept/decline incoming requests, split out from a tab inside
  `/mis-palcos` specifically so notification emails can link straight to it.
- **Emails now contain real links** to the relevant page instead of just
  telling the recipient to go check the app.
- **Login redirect preservation** (`?next=...`) — clicking an email link
  while logged out redirects to login, then lands back on the original
  destination afterward instead of a generic page.
- **7-day persistent login sessions** — previously the session cookie
  expired as soon as the browser closed.
- **Owners can rent too** — any account can submit rent requests for
  any box they don't own, and go through the full renter lifecycle (pay,
  get instructions, leave a survey) at `/mis-reservas`. Requesting your
  own box is blocked with a clear error, both in the UI (`Explore.tsx`,
  before the dialog even opens) and server-side (`create_rent_request` —
  the authoritative check). Since the single account model, a renter
  becomes an owner on the same account (see "Single account model").

## Tech stack

| Layer | Tech |
|---|---|
| Backend | Flask + SQLAlchemy, served by Gunicorn in production |
| Database | Postgres via [Neon](https://neon.tech) (pooled connection in production), schema migrations via Alembic |
| Email | [Resend](https://resend.com) API, verified custom domain (`palcosmx.com`) for real deliverability |
| Background jobs | Standalone `runner.py` (not an in-process scheduler), scheduled via a GitHub Actions workflow every 30 minutes — free on this private repo at this cadence; Render Cron Jobs have no free tier |
| Hosting | [Render](https://render.com) — a Docker-based web service + cron job, both built from one multi-stage `Dockerfile` |
| Frontend | React 19 + TypeScript, Vite, Tailwind CSS v4, [wouter](https://github.com/molefrog/wouter) (routing), TanStack Query, react-hook-form + zod, shadcn/Radix UI, Framer Motion, Sonner (toasts) |
| Auth | Server-signed Flask session cookies (7-day persistence), no third-party auth provider |
| Local env | `python-dotenv` loads `.env` (gitignored) automatically |

## Run it

The backend's Python is managed with [uv](https://docs.astral.sh/uv/); the
frontend is a Vite + React app under `frontend/` (needs Node.js + npm).

**Environment:** copy `.env.example` to `.env` and fill in `PALCOS_DATABASE_URL`
(a Postgres URL, e.g. from Neon — omit it to fall back to local SQLite),
`PALCOS_SECRET_KEY`, and optionally `RESEND_API_KEY`/`RESEND_FROM_EMAIL`/
`APP_BASE_URL` if you want real notification emails locally (without a key,
they're printed to the console instead of sent).

**Production-style (one server):** build the frontend once, then Flask
serves both the API and the built SPA:

```powershell
cd frontend; npm install; npm run build; cd ..
uv sync
uv run python app.py
```

Then open **http://localhost:5050**. Run from the repo root — the SQLite
file (`palcos.db`) is created relative to the working directory (only used
if `PALCOS_DATABASE_URL` is unset).

**Frontend development (two terminals):** hot reload via the Vite dev
server, which proxies `/api` to Flask:

```powershell
# terminal 1
uv run python app.py

# terminal 2
cd frontend
npm run dev
```

Then open **http://localhost:3000**.

**Notification runner:** `runner.py` is not started automatically by
`app.py` — it's a separate process, meant to run on a schedule (in
production, Render's Cron Job; locally, just invoke it manually whenever you
want to test the notification pipeline):

```powershell
uv run python runner.py
```

## Demo / seed data

On first run against an empty database, `seed()` in `app.py` creates 3
stadiums (Azteca, Monterrey, Jalisco), 12 boxes with one listing each, and
the 3 owner accounts described above. Every row it creates is tagged
`is_seed_data=True`, so demo data stays distinguishable from real owners /
boxes once onboarding brings in the real thing — filter on that column
rather than assuming everything in a table is real.

Delete `palcos.db` to reset to the seed data (SQLite only — on Postgres,
delete the seeded rows directly).

## What's in here

- `models.py` — the core classes from the roadmap's "Data Structure
  definitions" (`PrivateBox` with `add_listing()` / `remove_listing()`,
  `Stadium`, `User` with an optional `OwnerProfile`), now persisted as
  SQLAlchemy models. Passwords are hashed with werkzeug.
- `db.py` — SQLAlchemy plumbing. Defaults to SQLite (`palcos.db`); set
  `PALCOS_DATABASE_URL` for Postgres in production. Schema is managed by
  Alembic (`migrations/`): on startup the app upgrades the database to the
  latest migration automatically. To change the schema: edit `models.py`,
  then `uv run alembic revision --autogenerate -m "describe change"` and
  restart (or `uv run alembic upgrade head`).
- `booking_engine.py` — every method from "Booking Engine functionalities":
  renter actions (`create_rent_request`, `submit_payment`,
  `get_instructions`, `post_visit_survey`), system actions
  (`process_rent_request`, `accept_booking`, `reject_booking`,
  `process_payment`, `available_boxes`), accounts (`create_account`,
  `ensure_owner_profile`, `set_owner_status`), owner actions
  (`create_private_box`, `add_listing`, `remove_listing`), and the renter
  feed (`suggest_stadium`,
  `filter_by_location`, `filter_by_stadium`, `show_best_deals`).
- `auth.py` — session-based auth + onboarding: signup (Screen 1), emailed
  OTP confirmation (Screen 2, via `notifications.py`, sent inline rather
  than through `runner.py` since it's needed right away), login/logout/me.
  Identity lives in a server-signed session cookie (7-day persistence);
  set `PALCOS_SECRET_KEY` in the environment for anything beyond local dev.
- `payments.py` — the money rules (payment plan, cancellation refunds) and
  every Stripe call: Checkout Sessions, off-session balance charges, the
  deposit hold/capture/release, refunds, webhook parsing, and the simulated
  twin of each when no key is set.
- `notifications.py` — outbound emails: the signup/resend confirmation
  code (sent inline from `auth.py`) and the rent-request lifecycle emails
  (sent by `runner.py`) via Resend; simulated (printed) without an API key.
- `runner.py` — standalone job that drives the notification/deadline
  pipeline; decoupled from the web process on purpose (see "Tech stack").
- `app.py` — the Flask REST API over the engine, plus the SPA catch-all
  that serves `frontend/dist`. Identity is derived from the session
  (`/api/my/...` routes); the owner capability (`owner_required`,
  `verified_owner_required` in `auth.py`) and ownership are enforced
  server-side (you can only manage your own boxes/requests).
- `scripts/approve_owner.py` — manual owner review (see "Single account
  model").
- `Dockerfile` / `render.yaml` — production deployment: a multi-stage Docker
  build (Node builds the SPA, Python serves everything) shared by both the
  web service and the cron job.
- `frontend/` — the React + Tailwind SPA (TypeScript, Vite, wouter,
  TanStack Query, shadcn/Radix components). Routes: `/` landing (live
  best-deals grid), `/explorar` catalog + request dialog, `/acceso`
  login/signup, `/confirmar` OTP confirmation, `/preferencias` renting
  preferences, `/mis-reservas` renter lifecycle, `/publicar` start owner
  onboarding, `/bienvenida` owner onboarding, `/mis-palcos` owner
  dashboard (boxes + earnings), `/solicitudes` owner's incoming requests.

## How it maps to the roadmap's screens

- Screen 1 (create account) → `/acceso` (name, email, password, city — no
  account type; a social account is asked for at the first rent request so
  owners can vet requests).
- Screen 2 (confirm account) → `/confirmar` (OTP input). The code is
  emailed via Resend; without `RESEND_API_KEY` configured it falls back to
  being shown on screen and printed to the server log instead. Unconfirmed
  users can browse but can't transact (create boxes/listings, request, pay)
  until confirmed.
- Screen 3 (preferences) → `/preferencias` (onboarding) and the
  Preferencias card in `/mis-reservas`: price range, capacity bucket,
  preferred stadiums, preferred teams, location.
- Screen 4 (main landing page / feed) → the `/` landing plus `/explorar`,
  with filter-by-stadium, sort by price/capacity, "Sugeridos para mí",
  "Cerca de mí", and "Mejores Ofertas".
- Screens 5–7 (submit payment, confirmation + instructions, survey) → the
  request lifecycle in `/mis-reservas`: Pagar y confirmar → Ver
  instrucciones → Dejar comentarios.

## Notes on what's simplified for the prototype

- Payments use Stripe Checkout in test mode when `STRIPE_SECRET_KEY` is
  set, and are simulated otherwise (see "Payments"). Owner payouts and
  dispute handling are not built.
- `POST /api/stadiums` is unauthenticated (there's no admin role yet).
- `preferred_teams` is collected and stored but not yet used in
  `suggest_stadium()` scoring.
- The fair-value model in `show_best_deals()` is a simple linear formula —
  swap in a proper market-comps model when you have data.
  (`filter_by_location()` now uses real haversine distance with a
  city-coordinates lookup for the renter's side.)
- SQLite by default when `PALCOS_DATABASE_URL` is unset — production uses
  Postgres (Neon); the same Alembic migrations apply either way.
