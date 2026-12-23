# PalcosMX — working agreement for agents

Read this first, then `docs/STATUS.md` (where the project stands and what is
next), then `docs/HANDOFF.md` (architecture), `GLOSSARY.md` (vocabulary) and
`docs/adr/` (decisions). Update `docs/STATUS.md` at the end of every session.

## Rules from the owner (Mauricio)

- Branch before the first edit. Never edit on `main`.
- Small commits, one logical change each, verified before the next.
- Commits end with a `Co-Authored-By: Claude Sonnet 5 <noreply@anthropic.com>`
  trailer, per this fork owner's (Javier's) standing instruction — this
  overrides the no-attribution convention this file originally shipped with.
- Never print, log or commit secrets. `.env` is gitignored.
- UI copy in Spanish. Keep the existing visual language.
- Engine and auth methods only `flush()`; the request commits (`app.py`).
- The owner makes product calls by delegating; when a decision is needed,
  pick the simplest option, state it, keep going.

## How work flows

1. One task per branch, named `feat/...`, `fix/...` or `docs/...`.
2. `uv run pytest` must pass. Check the exit code; never pipe it into
   `tail` inside a `&&` chain that commits or pushes.
3. `cd frontend && npm run check && npm run build` must pass.
4. Merge to `main` by fast-forward (or a PR when the owner wants review).
   A push to `main` deploys production on **Render** (not Vercel — see
   "Infrastructure"). Any migration runs there automatically on boot
   (`db.py`'s `init_db()` calls `alembic upgrade head`).
5. There's no separate preview environment here: local dev and the Render
   deployment share the same Neon database (the direct connection string
   locally, the pooled one in `render.yaml`). A migration is still safe to
   push — it's been tested against a copy of production data before
   landing — but there's no isolated preview DB to try it on first the way
   Mauricio's upstream Vercel setup has.
6. Delete merged branches. Only `main` lives on origin.
7. Several agents may work at once. Each works in its own worktree and
   branch; two agents never edit the same files. Check `git status` for
   foreign edits before every patch.

## Commands

```bash
uv sync && cd frontend && npm install && npm run build && cd ..
uv run python app.py                         # http://localhost:5050
uv run pytest -q                             # isolated temp SQLite, Stripe never reached
uv run alembic revision --autogenerate -m "" # after editing models.py
uv run python scripts/approve_owner.py <email>
```

Tests and scripts must use a temporary database via `PALCOS_DATABASE_URL`;
`app.py` seeds demo data at import. Passwords in tests need 8+ characters.

## Infrastructure

This is Javier's independent fork — it does not share any production
infrastructure with Mauricio's upstream (separate Neon project, separate
deployment, separate domain). The notes below describe *this* fork's setup.

- GitHub `JavierArevalo/PalcosMX` (origin) — this is the real origin here;
  push to it normally. A `mau` remote tracks `Mau-Hurtado/PalcosMX` (his
  actively-developed upstream) purely so future updates from him can be
  pulled in deliberately; nothing here should ever push to `mau`.
- Hosting: **Render**, not Vercel — a Blueprint (`render.yaml`) defining just
  the web service (`palcos`, Docker + gunicorn, free plan). Auto-deploys on
  push to `main`. Live at https://palcosmx.com (custom domain, verified and
  SSL-active). On its own Render account, deliberately separate from any
  other project, specifically so one project's billing/suspension can't
  affect another's.
- Background jobs: `runner.py` runs via a **GitHub Actions** workflow
  (`.github/workflows/runner.yml`) on a 30-minute schedule — not a Render
  Cron Job (Render Cron Jobs have no free tier at all; this repo is
  private, so Actions minutes aren't unlimited either, but 30-minute
  cadence comfortably fits the free allowance — see README for the math).
  Needs 4 repo secrets set (Settings -> Secrets and variables -> Actions):
  `PALCOS_DATABASE_URL` (pooled), `RESEND_API_KEY`, `RESEND_FROM_EMAIL`,
  `APP_BASE_URL`.
- Database: Neon Postgres, a separate project from Mauricio's
  (`ep-super-flower-axpb8dnd`) — pooled connection string for both Render
  and the GitHub Actions runner, direct connection string for local dev.
  No separate preview branch; see "How work flows" above.
- Domain: `palcosmx.com`, registered and DNS-managed through **Cloudflare**
  (not Vercel). SPF/DKIM/DMARC verified there for Resend; root and `www`
  CNAMEs point at Render (DNS only, not proxied — Render needs direct
  visibility for domain verification/SSL; safe to revisit proxying later).
- Stripe: no key configured on this deployment yet — payments stay in the
  self-reported "Marcar Pago Completado" fallback mode. See README's Next
  Steps (marked high priority).
- Env vars actually set on Render right now: `PALCOS_DATABASE_URL`,
  `PALCOS_SECRET_KEY`, `RESEND_API_KEY`, `RESEND_FROM_EMAIL`,
  `APP_BASE_URL`. Not yet set: `CRON_SECRET`, `PALCOS_ADMIN_EMAIL`,
  `STRIPE_SECRET_KEY`, `STRIPE_WEBHOOK_SECRET` — see `.env.example` for
  what each does.

## Gotchas

- `stripe-python` objects support `obj["k"]` and `"k" in obj`, not `.get()`.
- Money rules and constants live in `payments.py`; `payments.now()` is the
  one clock, pin it in tests.
- The runner moves money. It must run daily (`/api/cron/run` with `CRON_SECRET`).
- One pytest fixture setup has stalled for minutes on Windows; the suite
  still passes. See `docs/STATUS.md`.
