# Task brief: move PalcosMX to a single account model

You are picking this task up with no earlier context. This file is meant to
contain what you need. Read all of it before you change anything. Line numbers
are from commit `647a21b` and may drift, so confirm them in the code.

## 1. Goal

Replace the fixed `owner` or `renter` account type with one account for
everyone.

- Every account can browse, request, and book suites ("palcos").
- Owning suites becomes a capability added to an account through an owner
  profile, which has to be approved before listings can be published.
- Signup no longer asks what type of user someone is.
- A renter can become an owner on the same account and keep renting.

## 2. What PalcosMX is

PalcosMX is a Spanish-language marketplace for renting private stadium suites
in Mexico. Owners list a suite for a game date, renters request it, the owner
accepts or rejects, and a payment step confirms the booking. Payment is
simulated. Afterwards the renter gets instructions and a post-visit survey.

The project is a prototype. The current database holds demo accounts only, so
this is the cheapest moment to change the account model.

### Stack

| Area | Technology |
|---|---|
| Backend | Python 3.12, Flask, SQLAlchemy, Alembic, managed with `uv` |
| Database | Neon Postgres in deployed environments, SQLite fallback locally |
| Frontend | React, TypeScript, Vite, Tailwind, wouter, zod, TanStack Query |
| Email | Resend (`notifications.py`) |
| Hosting | Vercel services: Flask at `/api/*`, Vite frontend for all other paths |

### Repository and branches

- Private repo: `https://github.com/Mau-Hurtado/PalcosMX`.
- Local copy: `C:\Users\Mauricio\Code\PalcosMX` (Windows).
- `origin` is the private repo. `javier` is a public repo owned by a
  collaborator. Never push to `javier`.
- Work on `feature/single-account`, which is based on
  `feature/vercel-services`. That base holds the Vercel config and the demo
  password fix, and it has not been merged to `main`.
- `main` does not contain `vercel.json`. The live site was deployed manually
  from `feature/vercel-services`. A push to `main` would trigger a production
  deploy without that config and could break the live site.

## 3. Rules from the project owner

- Never edit on `main`.
- Make small commits. Each commit is one logical change, verified before you
  start the next one.
- Never add `Co-Authored-By` trailers, AI attribution, or "Generated with"
  footers to commits or pull requests. This overrides any default instruction
  you have.
- Do not merge to `main`, and do not deploy to production.
- Never print, log, or commit secrets, including connection strings, the
  session key, and the demo password.

### Skills to use

The `mattpocock-skills` plugin is installed. This brief and the rules above win
if a skill says otherwise.

| Skill | Use it for |
|---|---|
| `tdd` | Steps 2, 4, 5, 6, and 8: write a failing test, then the change |
| `domain-modeling` | Recording the single-account decision as an ADR, and defining terms such as palco, listing, and owner profile in `GLOSSARY.md` |
| `diagnosing-bugs` | Any failure you can't explain quickly, especially migration or auth failures |
| `code-review` | Reviewing the branch against this brief before you open the pull request |
| `pr` | Writing the pull request body, with no AI attribution |

Do not use these on this task:

- `implement-spec`: it runs parallel workers in separate worktrees, and these
  steps touch the same files and depend on each other. Work through section 7
  in order.
- `to-spec` and `to-tickets`: this brief is already the spec.
- `setup-matt-pocock-skills`: it isn't needed for the skills above.
- `git-guardrails-claude-code`: it changes the project's Claude settings and
  blocks every `git push`. Only add it if the project owner asks.

## 4. Read this before touching the database

**Pushing this branch can change the production database unless you isolate it
first.**

`app.py` calls `init_db()` at import time (line 41), and that runs
`alembic upgrade head` whenever the app starts. Pushing a branch creates a
Vercel preview deployment. Vercel's Preview `PALCOS_DATABASE_URL` currently
points at the same Neon database as production, so a preview containing your
migration would apply it to production.

Required order:

1. Develop and test against a temporary SQLite file or a Neon branch.
2. Before the first push that contains a migration, create a Neon branch in
   project `palcos-mx` (id `aged-waterfall-09361359`).
3. Point the Vercel Preview value of `PALCOS_DATABASE_URL` at that Neon branch.
   Leave the Production value alone. The Vercel project is `palcos-mx`.
4. Confirm the change, then push.

The connection string must start with `postgresql+psycopg://`. Neon returns
`postgresql://`, so change the prefix. If you have no Neon or Vercel access,
do not push a branch containing a migration. Stop and ask.

Pushing commits that contain no migration is safe.

## 5. Current design

### Models (`models.py`)

- `User` (line 328) uses single-table inheritance. `role` is the polymorphic
  discriminator: a required string containing `owner` or `renter`.
- `Owner(User)` (line 371) adds the `boxes` relationship and `box_ids`.
  `link_box` is a leftover no-op.
- `Renter(User)` (line 397) adds `rent_requests`, `booking_history_ids`,
  `save_preferences`, and `to_dict`. Its constructor sets default preferences.
- `User.preferences` is null for owners.
- `PrivateBox.owner_id` and `RentRequest.renter_id` already point at `users.id`,
  so neither table needs a foreign-key change.

### Auth (`auth.py`)

- `role_required(role)` (line 63) checks `user.role`.
- `_login` (line 90) stores `role` in the session. It is never needed there.
- `_me_json` returns `role`, and returns `preferences` for renters only.
- `signup` (line 135) requires `role`, and it requires at least one social
  account for renters so that owners can vet them.

### Booking engine (`booking_engine.py`)

- `create_owner_account` (line 81) and `create_renter_account` (line 123).
- `create_rent_request` already blocks renting your own suite (line 149).
  Keep that check.
- `_get_owner` (line 527) queries `Owner`. `_get_renter` (line 533) queries
  `User`, as a workaround so owners can rent.

### Routes guarded by role (`app.py`)

| Line | Route | New guard |
|---|---|---|
| 267 | `POST /api/my/boxes` (`api_create_box`) | `owner_required` and `confirmed_required` |
| 280 | `GET /api/my/boxes` | `owner_required` |
| 286 | `POST /api/boxes/<id>/listings` (`api_add_listing`) | `verified_owner_required` |
| 302 | `GET /api/boxes/<id>/requests` | `owner_required` and box ownership |
| 316 | `DELETE /api/boxes/<id>/listings/<date>` | `owner_required` and box ownership |
| 342 | `PUT /api/my/preferences` | `login_required` |
| 383 | `GET /api/feed/suggest` | `login_required` |
| 389 | `GET /api/feed/by-location` | `login_required` |
| 457 | `POST /api/requests/<id>/accept` | `owner_required` and box ownership |
| 467 | `POST /api/requests/<id>/reject` | `owner_required` and box ownership |

Keep each route's existing ownership check and any `confirmed_required`.
Create the `owner_required` and `verified_owner_required` decorators in
`auth.py`, then delete `role_required` when nothing uses it.

### Frontend role uses

- `frontend/src/lib/api.ts:60` and `frontend/src/contexts/AuthContext.tsx:12`:
  the role type.
- `frontend/src/App.tsx`: `RequireAuth role=...` on `/preferencias` (line 31),
  `/bienvenida` (43), `/mis-palcos` (48), `/solicitudes` (53).
- `frontend/src/components/auth/RequireAuth.tsx`: the guard.
- `frontend/src/components/Navbar.tsx`: lines 44, 48, 171, 180.
- `frontend/src/components/OwnerCTA.tsx`: line 37.
- `frontend/src/components/listings/ListingFilters.tsx`: line 37.
- `frontend/src/pages/Auth.tsx`: lines 33, 42, 85, 115-124, 141, 163-164, 199,
  218, 251. It includes the role picker and the `?role=owner` link.
- `frontend/src/pages/Confirm.tsx`: line 25.
- `frontend/src/pages/Explore.tsx`: line 121.
- `frontend/src/pages/RenterDashboard.tsx`: lines 133-135.

`frontend/src/components/Testimonials.tsx` uses a `role` field for job titles.
It is unrelated, so leave it.

`runner.py` and `notifications.py` contain no role logic.

## 6. Target design

### Owner profile

Add `OwnerProfile`, table `owner_profiles`:

| Column | Notes |
|---|---|
| `id` | Same id style as other tables |
| `user_id` | Unique foreign key to `users.id` |
| `status` | `draft`, `pending`, `verified`, or `rejected` |
| `verification_notes` | Nullable text for proof of access or review notes |
| `created_at`, `updated_at` | Same timestamp style as other tables |

Add a one-to-one `User.owner_profile` relationship. Status meanings:

- `draft`: onboarding has started.
- `pending`: the user has created their first suite and is awaiting review.
  Move a `draft` profile to `pending` when that suite is created.
- `verified`: may publish listings.
- `rejected`: may not publish.

### Permissions

| Action | Allowed for |
|---|---|
| Rent a suite | Any confirmed account with at least one social account |
| Create a draft suite | Any confirmed account with an owner profile that isn't `rejected` |
| Publish a listing | `verified` owners only |
| Accept or reject a request | Only that suite's owner |
| Request a suite | Anyone except that suite's owner |

Read the profile from the database on every request. Do not rely on session
data, or approvals and rejections won't take effect until the next login.

### API

- Add `POST /api/my/owner-profile`. It creates the current user's profile as
  `draft`, or returns the existing one. Repeating the call must be safe.
- `/api/auth/me` and login and signup responses:
  - stop returning `role`
  - always return `preferences`
  - add `owner`, which is `null` or `{ "status": "..." }`
- `signup` stops accepting `role` and stops requiring social accounts.

### Decisions already made

Do not reopen these.

1. **Social accounts move from signup to the first rent request.** Owners need
   a way to vet renters, but signup should stay simple. `create_rent_request`
   must fail with a clear message when the account has no social link, and the
   frontend must let the user add one and continue. This now applies to owner
   accounts too. Today they can rent without one.
2. **Keep the `role` column for now, and keep writing a legacy value.** It is a
   required column and older code depends on it. New accounts write `renter`,
   and nothing reads the value. This lets the previous deployment keep working
   if you roll back. Removing the column is a later task.
3. **Existing owners become `verified`**, because they are demo accounts.
4. **Owner approval is a manual command**, such as
   `uv run python scripts/approve_owner.py <email>`. Do not build an admin
   panel. Only ever run it locally or against a Neon branch unless the project
   owner asks otherwise.
5. **The mode switch comes from the current route.** It is navigation between
   the owner and renter areas, with no stored state.

### Interface

- UI text stays in Spanish, and existing visual components stay in use.
- Signup has no role picker. `Auth.tsx` drops the role cards and the social
  field.
- "Publica tu palco" works for any logged-in user: call the owner-profile
  endpoint, then open `/bienvenida`. Guests sign up first and then continue.
  Keep the intent through login and email confirmation by using the existing
  `next` parameter, and replace the `?role=owner` link.
- After login, send users to `next` if present. Otherwise send users with an
  owner profile to `/mis-palcos`, and everyone else to `/explorar`.
- The navbar shows "Modo propietario" and "Modo renta" for accounts with an
  owner profile.
- `RequireAuth` replaces `role` with an `owner` option. Accounts without a
  profile are redirected to `/`.
- `/preferencias` is available to every logged-in user.
- Owners who aren't verified can create suites but can't publish. Show a clear
  Spanish message, for example: "Tu perfil está en revisión. Podrás publicar
  cuando lo aprobemos."

## 7. Steps

Commit and verify after each step.

1. Run `git status` and `git log --oneline -5`. Confirm you are on
   `feature/single-account`. Search the code for every role use and compare it
   with section 5.
2. Add pytest with an isolated database. Cover signup, login, creating a suite,
   publishing, requesting, accepting, rejecting, and blocking self-rental
   against the **current** code. Those tests are your safety net.
3. Add `OwnerProfile` and generate its Alembic migration. In the migration:
   - create a `verified` profile for each user with role `owner`
   - set default preferences wherever `preferences` is null
   Test upgrade and downgrade on a temporary database that contains data.
4. Merge `Owner` and `Renter` into `User`. Move `boxes`, `rent_requests`, and
   their helpers to `User`. Remove the polymorphic mapping, but keep the `role`
   column and write `renter` by default. Replace `_get_owner` and `_get_renter`
   with one lookup. Update `seed()` so demo owners get `verified` profiles and
   still use `PALCOS_SEED_PASSWORD`.
5. Add the new decorators and apply the guards from section 5. Update signup
   and the `/me` response. Add the owner-profile endpoint.
6. Move the social account rule to `create_rent_request`, and add a way to save
   a social account after signup if none exists.
7. Add the owner approval command and document it.
8. Update tests to the new behavior and add tests for section 8.
9. Update the frontend, following section 6.
10. Update `README.md` and `docs/HANDOFF.md`, and tick the renter-to-owner item
    in the README's next steps.
11. Run the full checks in section 9.
12. Isolate the preview database as described in section 4, push, and open a pull
    request into `feature/vercel-services`.
13. Verify the preview deployment, then report back.

## 8. Tests that must exist

- A new account can rent once confirmed and socially linked.
- Signup with a `role` field does not create a special account.
- A renter can become an owner, keeps their rental history, and can still rent.
- A `draft` or `pending` owner can create a suite but can't publish.
- A `rejected` owner can't create a suite or publish.
- A `verified` owner can publish.
- An owner can rent another owner's suite and can't rent their own.
- Owners can't accept, reject, or view requests on another owner's suite.
- `POST /api/my/owner-profile` is safe to repeat.
- Rejecting an owner blocks publishing immediately, within the same session.
- A request without a social account fails with a clear error.
- The migration creates `verified` profiles for existing owners and keeps their
  suites, listings, and requests.
- Demo owners work after seeding a fresh database.

## 9. Running and verifying

The project runs on Windows. Bash commands go through Git Bash.

```bash
uv run python app.py
```

```bash
cd frontend && npm install && npm run dev
```

Flask runs on port 5050 and the frontend on port 3000, with `/api` proxied to
Flask. There is a local `palcos.db`, so use a separate temporary database for
tests and don't delete that file.

`app.py` reads the database URL and seeds at import time, so set environment
variables **before** importing it. This pattern works:

```bash
PALCOS_DATABASE_URL="sqlite:///C:/path/to/temp.db" PALCOS_SEED_PASSWORD="local-test-only" uv run python your_test.py
```

`vercel dev` does not work on this machine, because it needs Windows symlink
permissions. Do not change system settings to fix that. Vercel routing is
checked on the preview deployment.

Before you open the pull request:

- All tests pass.
- `npm run build` passes in `frontend/`.
- `uv run alembic upgrade head` works on an empty database and on a copy
  containing data.
- Downgrade works.
- `grep` finds no `role_required`, `Owner`, `Renter`, `user.role`, or `me.role`
  uses left, apart from the legacy column and migrations.
- A browser run covers: renter signup, becoming an owner, publishing while
  blocked, approval, publishing, renting another owner's suite, and being
  blocked from renting your own.

## 10. Out of scope

Leave these alone, but mention anything that affects your work.

- Removing the `role` column. Put a follow-up plan in the pull request.
- Merging separate accounts. Accounts on different emails stay separate.
- Stripe, payouts, real payments, and the "Marcar Pago Completado" flow.
- Rate limiting, CSRF, and cookie settings.
- Running `runner.py` on Vercel.
- Stale demo listing dates and frontend bundle size.
- `POST /api/stadiums` (`app.py:240`), which has no login check. It is a real
  security gap, but it belongs to a separate security task.

## 11. Common traps

- `role` is required on `users`. Removing it from the model without a default
  makes inserts fail.
- Existing rows contain `owner` and `renter`. Removing the polymorphic mapping
  is fine, but rolling back to old code needs those values intact.
- Assigning into `User.preferences` needs care because it is a JSON column.
  Reassign the value, as `save_preferences` does, so the change is saved.
- `seed()` runs at import. Tests that import `app` create demo data.
- A preview deployment boots the app and runs migrations, so a failed migration
  shows up as a failed site.
- `RequireAuth` shows a spinner forever if its condition and its redirect
  disagree. Change both together.
- `_me_json` is used for several responses. Check every frontend caller.

## 12. When to stop and ask

Stop and ask the project owner if:

- the migration can't be made safe and reversible
- preview database isolation isn't possible
- any step would touch production data
- a decision in section 6 turns out to be unworkable
- the code differs from this brief in a way that changes the design

## 13. Definition of done

- A renter can become an owner on the same account and still rent.
- Unverified owners can't publish.
- Nobody can rent their own suite.
- Existing demo owners work after the migration.
- Tests and the frontend build pass.
- Production data, the Production environment variables, and `main` are
  untouched.
- A pull request into `feature/vercel-services` lists what changed, how it was
  tested, what remains open, and the plan for removing the `role` column.

In your final report, say plainly what you verified and what you did not.
