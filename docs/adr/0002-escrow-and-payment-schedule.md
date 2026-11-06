---
status: accepted
date: 2026-11-06
---

# PalcosMX holds the money, and far-out bookings pay a reservation fee first

Part of the marketplace's value is being the trusted middleman, so every
charge lands in the platform's Stripe balance and the owner is paid out
later (Stripe Connect, not built yet). Payment timing follows a 7-day
window: a booking more than 7 days before the event pays a 20% reservation
fee at checkout and the balance is charged automatically to the saved card
7 days before the event; a booking inside the window pays in full. The 20%
damage deposit is held on the card only once the price is fully paid.

## Why the window

Card authorizations expire after about 7 days, so a deposit hold placed
weeks in advance would lapse before the event. Charging the full price
weeks out was rejected too: renters would see a large charge for an
uncertain plan, and refunds on cancellation would be large and frequent.
The fee keeps the date committed, the balance arrives when the event is
near, and the deposit hold always sits inside its validity window.

## Cancellation policy

- Renter, more than 7 days before: the reservation fee is kept.
- Renter, inside 7 days but more than 48 hours before: 50% of the price is kept.
- Renter, inside 48 hours: no refund.
- Owner, any time: full refund.
- The deposit hold is always released on cancellation.

The numbers are knobs at the top of `payments.py` and are the product
decision as of this date, not a technical constraint.

## Amendments (2026-11-06, payments hardening)

- Cutoffs are measured from the start of the event day in Mexico City.
- The deposit is held 2 days before the event, not when the balance is
  collected, so the hold outlives the event and the claim window.
- The amount kept on cancellation is a share of the price, not of what was
  paid: if only the fee is in hand, the difference is charged as a penalty
  or recorded as owed. Letting the balance fail costs the same as cancelling.
- An acceptance must be paid within 48 hours (24 inside the window) or it
  expires and the owner can accept someone else.
- A payment that completes after its request was superseded, rejected or
  cancelled, or a balance that arrives after the runner collected it, is
  refunded at once. Rejecting or cancelling expires the open Checkout.
- Chargebacks are recorded and freeze the payout; deposit claims need
  evidence and the renter has 72 hours to answer before a manual decision.

## Consequences

- A declined balance charge gives the renter 3 days to pay by card through
  Checkout; after that the booking is cancelled and the fee kept. The
  runner drives this, so it must run on a schedule in production.
- Deposits are released 2 days after the event unless the owner claims part
  of them; claims capture from the hold and email the renter the reason.
- Cancelling frees the date's booking record but does not republish the
  listing. The owner decides.
- Owner payouts and dispute handling are still open.
