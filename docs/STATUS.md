# Status — updated 2026-11-09

The living record of where PalcosMX stands. Every session ends by updating
this file: what landed, what is open, what the owner must do. Start from
`main`; read `CLAUDE.md` first.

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

## Production readiness (2026-11-09)

Live site: https://palcos-mx.com (bought 2026-11-09 through Vercel; www redirects;
`palcos-mx.vercel.app` still works). Code is complete for a first real
booking; configuration is not. Missing in Vercel Production:

| Variable | Effect while missing |
|---|---|
| `RESEND_API_KEY`, `RESEND_FROM_EMAIL` | Nobody can confirm an account: codes are never sent and production never shows them. Blocker. |
| `STRIPE_SECRET_KEY` | Payments refused (production never simulates). Sandbox key = test cards only; live key needs an activated Stripe account. |
| `CRON_SECRET` | The daily job never runs: no balance collection, deposit holds or expiries. |
| `PALCOS_ADMIN_EMAIL` | Chargeback and claim alerts only reach logs. |

First real booking path: the owner (Roberto) signs up, activates the owner
profile, gets approved with `scripts/approve_owner.py`, publishes dates; the
contact books that palco, not a demo one. Money stays in the platform's
Stripe balance; the owner is paid by hand until Connect exists.

## Open

- Owner payouts (Stripe Connect), `payment.owner_share` is only recorded.
- Payment ledger table (other agent, branch `fix/launch-blockers`).
- Drop `users.role`.
- One payments test's fixture setup occasionally stalls for minutes
  (`tests/test_payments.py::test_renter_cancelling_inside_the_window`,
  seen twice on Windows); the suite still passes. Investigate SQLite
  locking between the request session and the throttle connection.
