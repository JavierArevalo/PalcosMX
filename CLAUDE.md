# PalcosMX — working agreement for agents

Read this first, then `docs/STATUS.md` (where the project stands and what is
next), then `docs/HANDOFF.md` (architecture), `GLOSSARY.md` (vocabulary) and
`docs/adr/` (decisions). Update `docs/STATUS.md` at the end of every session.

## Rules from the owner (Mauricio)

- Branch before the first edit. Never edit on `main`.
- Small commits, one logical change each, verified before the next.
- No `Co-Authored-By` trailers or AI attribution in commits or PRs.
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
   A push to `main` deploys production on Vercel. Any migration runs
   there on boot.
5. A branch that adds a migration is safe to push: the default Preview
   `PALCOS_DATABASE_URL` points every preview at Neon `preview/shared`,
   never production. Add a branch-scoped Preview variable only to give a
   preview its own data; Vercel accepts it once the branch exists on
   GitHub (push a migration-free commit first).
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

- GitHub `Mau-Hurtado/PalcosMX` (origin). `javier` remote is a public fork: never push there.
- Vercel project `palcos-mx`, team `purveyors-of-fate`; production from `main`
  at https://palcos-mx.com (domain and DNS managed by Vercel; Resend uses it).
  Previews are behind Vercel Authentication.
- Neon project `palcos-mx` (`aged-waterfall-09361359`): production = branch
  `main`; previews use branch `preview/shared`.
- Stripe sandbox for tests; production has no live key yet.
- Environment variables: see `.env.example`. Production needs
  `PALCOS_DATABASE_URL`, `PALCOS_SECRET_KEY`, `RESEND_API_KEY`,
  `RESEND_FROM_EMAIL`, `APP_BASE_URL`, `CRON_SECRET`, `PALCOS_ADMIN_EMAIL`,
  and `STRIPE_SECRET_KEY` once payments go live.

## Gotchas

- `stripe-python` objects support `obj["k"]` and `"k" in obj`, not `.get()`.
- Money rules and constants live in `payments.py`; `payments.now()` is the
  one clock, pin it in tests.
- The runner moves money. It must run daily (`/api/cron/run` with `CRON_SECRET`).
- One pytest fixture setup has stalled for minutes on Windows; the suite
  still passes. See `docs/STATUS.md`.
