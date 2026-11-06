---
status: accepted
date: 2026-11-06
---

# One account for everyone, with ownership as a reviewed capability

Accounts used to be either an `owner` or a `renter` (SQLAlchemy single-table
inheritance on a `role` column), so a renter could not become an owner
without a second signup and owners needed a workaround to rent. We replaced
this with a single `User` model plus an optional `OwnerProfile`: any
confirmed account can rent, and owning suites is added to the same account
through a profile that goes through manual review (`draft` → `pending` →
`verified` or `rejected`). Only verified owners can publish listings.

## Considered options

- **Keep two account types and add an "upgrade" that rewrites `role`.**
  Rejected: it keeps the either/or model the product no longer wants, and a
  single string can't express "owner, but not yet approved".
- **A `roles` list per account.** Rejected: ownership needs a review
  status and notes, which is a record, not a flag.
- **Owner profile with status (chosen).** One row per account, one place
  for review state, and renting needs no special case at all.

## Consequences

- The `role` column stays and every new account writes `renter`. Nothing
  reads it; it exists so the previous deployment keeps working on rollback.
  Removing it is a separate task.
- Owner approval is a manual command (`scripts/approve_owner.py`), not an
  admin screen. The status is read from the database on every request so a
  decision applies immediately.
- The social-account requirement moved from signup to the first rent
  request, and now applies to owners too. Signup asks for nothing beyond
  name, email, password and city.
- Legacy owners were migrated as `verified` because they are demo accounts.
