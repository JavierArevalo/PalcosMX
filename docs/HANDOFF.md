# Palcos — Project Handoff (for Javier + his AI assistant)

> Audience: a developer (or AI coding assistant) picking this project up cold.
> Everything you need to run it, understand it, and continue the work is here.
> Last updated: 2026-11-06 (single account model on
> `feature/single-account`; see §1 and `docs/adr/0001-single-account-model.md`).
> Sections 4, 5 and 7 were refreshed 2026-12-25 to match this fork's actual
> current state — `docs/STATUS.md`'s "Current status" section and
> `CLAUDE.md` are the source of truth for anything that still looks stale
> here.

---

## 1. What Palcos is

"Airbnb for stadium private boxes" — a marketplace where **owners** list
their stadium suites for specific event dates and **renters** request, pay
for (simulated), and attend them. Built from the spec in
`docs/Palcos Technical Roadmap.pdf`.

**One kind of account.** Since the single account model (`docs/adr/0001`),
there are no owner/renter account types: every account can rent, and
owning suites is a capability added through an `OwnerProfile` with a
status (`draft` → `pending` → `verified` | `rejected`). Only `verified`
owners publish listings; approval is manual
(`uv run python scripts/approve_owner.py <email>`). The legacy `role`
column is still written (`renter`) but never read — dropping it is a
follow-up. Vocabulary lives in `GLOSSARY.md`.

Core loop: owner publishes a listing (box + date + price) → renter sends a
request with a note → owner accepts (competing requests for that date are
auto-rejected) → renter pays (deposit ≥ price; platform keeps 15%) → renter
gets access instructions → post-visit survey.

## 2. Architecture

| Layer | Tech | Where |
|---|---|---|
| Backend API | Flask + SQLAlchemy, session-cookie auth | `app.py`, `auth.py`, `booking_engine.py`, `models.py`, `db.py` |
| Database | Postgres (Neon) via `PALCOS_DATABASE_URL` in local `.env` (gitignored; `db.py` loads it via `python-dotenv`); falls back to SQLite (`palcos.db`) if unset. Schema managed by **Alembic** (`migrations/`) — the app auto-upgrades to head on startup. Schema change workflow: edit `models.py` → `uv run alembic revision --autogenerate -m "..."` → restart. `Stadium`/`PrivateBox`/`User` all carry `is_seed_data` (set by `seed()`) so demo rows stay distinguishable from real onboarded data in the same tables. | repo root |
| Payments | `payments.py` holds the rules and every Stripe call (simulated without `STRIPE_SECRET_KEY`). PalcosMX is the escrow. `POST /api/requests/<id>/checkout` → Stripe Checkout → `POST …/checkout/confirm` records the charge: a 20% reservation fee if the event is >7 days out (balance charged off-session by `runner.collect_balances` 7 days before; declined → 3-day grace via the same checkout route, then `runner.cancel_unpaid_balances`), else the full price. Fully paid → `_settle` holds a 20% deposit and `_lock_booking` rejects competitors. `POST …/cancel` (renter or owner, refund per `payments.refund_for`), `POST …/deposit/claim` (owner, after the event), `runner.release_deposits` 2 days after. The ledger lives in `RentRequest.payment` (charges, refunds, deposit, owner_share, payout_status). Statuses gained `reserved` and `cancelled`. See `docs/adr/0002`. | `payments.py`, `booking_engine.py` (Paying section), `runner.py` |
| Notifications | `notifications.py` sends the "new request" / "response reminder" / "auto-rejected" emails via Resend (`RESEND_API_KEY`/`RESEND_FROM_EMAIL` in `.env`). No key configured → simulated (printed), same pattern as the signup OTP. Best-effort: never raises. | `notifications.py` |
| Request lifecycle runner | `runner.py` — a standalone job, decoupled from the web process on purpose (not started by `app.py`). One pass per invocation: notify owners of new pending requests, remind them once `respond_by` passes (3 days after sent, or 7 days before the event if sooner), auto-reject + tell the renter if still no decision 12h after the reminder. Runs via a GitHub Actions workflow (`.github/workflows/runner.yml`) every 30 minutes — not Render Cron (no free tier) or Vercel Cron (this fork isn't on Vercel). | `runner.py`, `RentRequest.respond_by`/`owner_notified_at`/`reminder_sent_at` in `models.py` |
| Frontend | React 19 + TypeScript + Tailwind 4 + Vite SPA, Spanish UI, "Cinematic Dark Luxury" theme (gold on near-black, Cormorant Garamond + Outfit) | `frontend/` |
| Python deps | [uv](https://docs.astral.sh/uv/) (`uv sync`) | `pyproject.toml` |
| JS deps | npm | `frontend/package.json` |

**Key backend invariant — unit of work:** engine/auth methods only
`flush()`, never commit. The HTTP layer commits on success and rolls back on
error (`after_request` in `app.py`). The demo seed runs as ONE transaction.
Keep it this way: if you add an engine method, do not call
`db_session.commit()` inside it.

**Frontend/backend contract:** the SPA talks to `/api/*` with same-origin
session cookies. In dev, Vite (port 3000) proxies `/api` to Flask (5050).
In prod, Flask serves the built SPA from `frontend/dist` via a catch-all
route (Flask's built-in static handling is disabled on purpose — it
shadowed deep links like `/explorar`).

## 3. How to run it

Prereqs: [uv](https://docs.astral.sh/uv/) and Node.js 20+ with npm.

**Option A — production-style (one server):**
```powershell
cd frontend; npm install; npm run build; cd ..
uv sync
uv run python app.py
# open http://localhost:5050
```

**Option B — frontend development (hot reload, two terminals):**
```powershell
# terminal 1
uv run python app.py

# terminal 2
cd frontend
npm run dev
# open http://localhost:3000
```

**Demo accounts** (pre-confirmed owners, seeded on first run):
`sofia@example.com` / `ricardo@example.com` / `mariana@example.com`,
password from `PALCOS_SEED_PASSWORD` (random if unset). Other accounts: sign up in the UI — the email confirmation
is simulated and the 6-digit code is shown on screen (and in the server
log).

**Reset the database:** stop the server, delete `palcos.db`, start again.
⚠️ Windows gotcha: Flask's debug reloader spawns a child process that can
survive killing the parent and keeps `palcos.db` locked — kill all
`python.exe` processes running `app.py` before deleting the file.

**Type-check the frontend:** `cd frontend && npx tsc --noEmit` (run it from
`frontend/`, not the repo root).

## 4. Repo state (as of this handoff)

- `main` on GitHub (`JavierArevalo/PalcosMX`, private) is the single shared
  repo going forward. Mauricio's independently-developed fork (65 commits)
  was merged in after a verified migration dry-run and a full passing test
  suite — his `main` remote is tracked as `mau` purely to pull future
  updates deliberately; nothing pushes to it.
- Deployed to production on Render (own billing-isolated account), not
  Vercel/Railway — see `CLAUDE.md`'s "Infrastructure" section for the full
  current setup (Neon project, Cloudflare DNS, GitHub Actions cron, env
  vars actually set).
- Since the merge: all 13 points of real tester feedback resolved (two
  rounds), a 110-persona consumer-panel simulation run with every
  actionable finding shipped, and a full invite-only private-listing
  feature built end to end (`is_private` on `Listing`, migration
  `74a7f61f5f44`, `GET /api/listings/<listing_id>`, `/palco/<listing_id>`).
  See `docs/STATUS.md`'s "Current status" section for the complete,
  up-to-date list — this file's architecture/API/conventions sections
  below stay accurate across that churn, but don't try to track status here.
- Alembic schema migrations + `PALCOS_DATABASE_URL` env configuration are
  merged: "delete `palcos.db` on schema change" is no longer the workflow
  (deleting it still works as a demo-data reset — see the Database row
  above).
- The map's OSM/CARTO attribution is intentionally hidden for the private
  demo; restore it before any public deploy (note in
  `frontend/src/components/listings/StadiumMap.tsx`).
- The design source demos live in Mauricio's
  `Downloads\palcos_manus_version` (foundation: typography, OKLch tokens,
  landing sections) and `Downloads\palcos_base44_version` (stolen touches:
  testimonial carousel, gold scrollbar, hero particles, owner money-stats
  copy). They are reference-only; nothing imports from them.

### Frontend map (`frontend/src/`)

- `App.tsx` — wouter routes: `/` landing · `/explorar` catalog ·
  `/palco/:id` a single invite-only listing's direct link
  (`pages/PrivateListing.tsx` — no auth required to view; reuses
  `ListingCard`/`RequestDialog` unchanged, fetched from
  `GET /api/listings/<id>`, which deliberately bypasses the feed's
  `is_private` filter) · `/acceso` login/signup · `/confirmar` OTP ·
  `/preferencias` renter onboarding · `/mis-reservas` renter dashboard ·
  `/bienvenida` owner onboarding wizard (registrar palco → disponibilidad →
  choice hub; `components/owner/Onboarding*Step.tsx` — the availability
  step has a "Privada" checkbox that creates an invite-only listing and
  copies its direct link) · `/mis-palcos` owner dashboard (`BoxCard.tsx`
  shows a lock badge + copy-link button on private listings) · `/publicar`
  starts owner onboarding (`pages/BecomeOwner.tsx`: POST owner-profile,
  then `/bienvenida`; guests get `/acceso?next=/publicar` and the intent
  survives signup + OTP). Guards via `components/auth/RequireAuth.tsx`
  (`owner` prop = needs an owner profile). After OTP confirmation, `next`
  wins; otherwise owners-in-progress land on `/bienvenida`, everyone else
  on `/preferencias`. The navbar's "Modo propietario" / "Modo renta" is
  derived from the current route.
- `components/HashLink.tsx` — `HashLink` + root-mounted `ScrollToHash`
  make `/#section` links scroll correctly from any page (plain wouter
  links can't); used by the navbar, footer, and owner CTA.
- `contexts/AuthContext.tsx` — mirrors `GET /api/auth/me` via TanStack
  Query; exposes login/signup/confirm/resend/logout; holds the demo
  confirmation code.
- `lib/api.ts` — fetch wrapper + all API types. 403s with
  `needs_confirmation` trigger a central toast with a "Confirmar" action;
  `needs_social_media`, `needs_owner_profile` and `owner_status` are
  exposed on `ApiError` (the request dialog uses the first to offer
  `components/auth/SocialMediaForm.tsx` inline).
- `components/listings/` — shared `ListingCard` (used by landing +
  explore; shows the rating badge), filters, request dialog, and
  `StadiumMap` (Leaflet + Carto dark tiles; Lista/Mapa toggle lives in
  `pages/Explore.tsx`). `components/owner/`, `components/renter/` —
  dashboard pieces. `components/ui/` — 19 shadcn components (don't add
  more unless used).
- Hero search (`HeroSection.tsx`) passes `?ciudad=`/`?fecha=` to
  `/explorar`, which applies them client-side with removable chips.
- The owner dashboard reads incoming requests from the
  `requested_dates`/`booking_history` embedded in `GET /api/my/boxes` —
  no separate requests endpoint needed.

### API quick reference

Auth: `POST /api/auth/signup|confirm|resend-code|login|logout`,
`GET /api/auth/me`, `POST /api/auth/owner-profile` (start owner
onboarding, idempotent), `PUT /api/auth/social-media`. `/me`, login and
signup return `owner` (`null` or `{"status": ...}`) and always
`preferences`; `role` is gone. Feeds: `GET /api/feed/available|best-deals|suggest|
by-location|by-stadium/<id>?sort_by=price|capacity`. Owner:
`GET|POST /api/my/boxes`, `POST /api/boxes/<id>/listings` (accepts
`is_private`; a private listing never appears in any feed —
`available_boxes()` excludes it outright — reachable only via
`GET /api/listings/<listing_id>`, which deliberately bypasses that filter
for the `/palco/<id>` direct-link page; no invite code beyond the link
itself, same access model as every other id in this app),
`DELETE /api/boxes/<id>/listings/<date>`. Lifecycle:
`POST /api/requests` → `POST /api/requests/<id>/accept|reject` →
`POST /api/requests/<id>/checkout` (returns `{url}`; null url = simulated and
already paid) → `POST /api/requests/<id>/checkout/confirm` `{session_id}` →
`GET /api/requests/<id>/instructions` → `POST /api/requests/<id>/survey`.
`POST /api/requests/<id>/cancel` (renter or owner), `POST
/api/requests/<id>/deposit/claim` `{amount, reason}` (owner, after the
event). Request JSON carries `payment_plan` (accepted) and `cancellation`
(refund preview) so the UI can say what will happen. `POST
/api/requests/<id>/payment` is the legacy self-reported payment, refused
once Stripe is configured. `POST /api/stripe/webhook` is Stripe's.
`GET /api/my/requests`, `PUT /api/my/preferences`. Feed entries include
`rating` (avg of survey `box_experience`, or null) and `review_count`, plus
`charge_now`/`payment_mode` (`payments.plan_for` — what a renter actually
pays today, not just the full price; `ListingCard.tsx` shows "Desde $X hoy"
when `payment_mode` is `"reservation"`).
Errors are `{"error": "..."}`; confirmation-gated 403s add
`"needs_confirmation": true`, a rent request without a linked social
account adds `"needs_social_media": true`, and owner-gated 403s add
`"needs_owner_profile": true` or `"owner_status"`.

## 5. Project conventions (please keep)

1. **Branch before the first edit** — never work directly on `main`
   (`git checkout -b feature/...`).
2. **Commits DO carry AI attribution** — a `Co-Authored-By: Claude
   Sonnet 5 <noreply@anthropic.com>` trailer. This fork's owner (Javier)
   explicitly overrides the inherited "no AI attribution" convention this
   file originally shipped with — see `CLAUDE.md`.
3. **Spanish UI copy** throughout the frontend.
4. **Unit of work** — engine/auth methods flush, never commit (see §2).
5. **No native `prompt()`/`alert()`** — they're unsupported in IDE preview
   webviews and blockable in browsers. Use the shadcn `<Dialog>` and
   sonner toasts already in place.
6. Match the existing visual language: OKLch gold/black tokens, Cormorant
   Garamond for display text, Outfit for UI text (see
   `frontend/src/index.css`).

## 6. How to verify changes (manual E2E script)

With a fresh DB: (1) guest sees real listings on `/` and `/explorar`;
(2) signup → OTP confirm → preferences → request a suite: the dialog asks
for a social account first, then sends; (3) same account clicks "Publica
tu palco" → `/bienvenida` wizard (registrar palco → publicar
disponibilidad): publishing is blocked with "Tu perfil está en revisión…"
→ run `scripts/approve_owner.py <email>` → publishing works and the
listing appears in `/explorar`; (4) that owner can request another
owner's suite and is blocked from their own; (5) a demo owner sees the
request under Solicitudes with the renter's name/history → Aceptar;
(6) renter pays (Pagada) → Ver instrucciones (Completada) → survey;
(7) also test Rechazar with a reason, `--reject` blocking publishing on
the very next click, duplicate-email signup (409), and an unconfirmed
account hitting the request gate (toast + banner). Prod-mode: after
`npm run build`, hard-refresh deep links on :5050 and confirm
`/api/stadiums` still returns JSON.

## 7. Recommended next steps (in priority order)

This list is superseded by `docs/STATUS.md`'s "Current status" section,
which is the one updated every session — check there first. As of
2026-12-25:

1. **(High priority) Configure live Stripe keys** — `STRIPE_SECRET_KEY` /
   `STRIPE_WEBHOOK_SECRET` on the Render deployment. The escrow lifecycle
   is fully built (fee, balance, deposit, refunds, penalties, acceptance
   deadline, disputes); it's just not switched on in production yet.
2. **(High priority) Owner payouts** — Stripe Connect Express onboarding +
   a transfer of `owner_share` after the event. `payment.owner_share` is
   only recorded today, never transferred.
3. **(High priority) Execute the outreach roadmap** —
   `docs/OUTREACH_ROADMAP.md` has contacts identified and sequenced;
   nothing has been sent yet.
4. **Box photo uploads** — every box currently shares one of three stock
   photos by stadium (`frontend/src/lib/images.ts`); real per-box photos
   are the biggest remaining visual gap.
5. **Use `preferred_teams` in suggest scoring** — collected in
   onboarding, ignored by `booking_engine.suggest_stadium()`.
6. **Secure `POST /api/stadiums`** — currently unauthenticated (needs an
   admin concept, or restrict to owners).
7. **Code-split the bundle** — now over 1 MB minified. Lazy-load the
   dashboard routes (`React.lazy`) and consider `manualChunks` for
   framer-motion and leaflet.
8. **(Low priority)** Full multi-payer group payment-splitting, co-owner
   revenue-split support, dropping the legacy `users.role` column, and
   deleting the old suspended Render account — see `docs/STATUS.md` for
   why each is deliberately low priority.

## 8. Known quirks

- `npx tsc --noEmit` must run from `frontend/` — from the repo root, npx
  downloads a broken `tsc` package.
- Git warns `LF will be replaced by CRLF` on Windows commits — harmless.
- `frontend/dist/` and `frontend/node_modules/` are gitignored; a fresh
  clone must `npm install && npm run build` before Flask can serve the UI
  (Flask returns a friendly 503 telling you this).
- The seeded demo data can be mutated by manual testing (accepted
  requests auto-reject competitors; owners can delete listings). Deleting
  `palcos.db` restores the pristine seed.
