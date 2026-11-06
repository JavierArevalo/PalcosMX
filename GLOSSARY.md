# PalcosMX

A Spanish-language marketplace for renting private stadium suites in Mexico.
Owners publish a suite for an event date, renters request it, the owner
accepts, and a payment confirms the booking.

## Language

### Accounts

**Account**:
One registered person. Every account can browse, request and book palcos;
owning palcos is a capability added to the same account, not a different
kind of account.
_Avoid_: renter account, owner account, user type, role

**Owner profile**:
The owner capability attached to an account, with a review status. An
account has at most one.
_Avoid_: owner account, owner role, upgrade

**Owner**:
An account that has an owner profile, whatever its status.
_Avoid_: propietario (in code), landlord

**Verified owner**:
An owner whose profile has been approved in review. Only verified owners can
publish listings.

**Renter**:
Any account acting as the person requesting or booking a palco. Owners are
renters too when they request someone else's palco.
_Avoid_: arrendatario (in code), guest, customer

**Owner mode / renter mode**:
Which area of the app an owner is currently using (their palcos and
requests, or exploring and reserving). It is where they are, not something
the account stores.

**Social account**:
A public social-media handle linked to an account, which owners use to vet
renters. Required before an account's first rent request.
_Avoid_: social link, social handle (in prose), social media

**Confirmed account**:
An account whose email has been verified with the emailed code. Only
confirmed accounts can transact.

### Review

**Owner profile status**:
Where an owner profile stands in review: `draft` (onboarding started),
`pending` (first palco registered, awaiting review), `verified` (may
publish) or `rejected` (may not register or publish).
_Avoid_: approval state, verification level

**Owner review**:
The manual decision that moves an owner profile to verified or rejected.
_Avoid_: approval flow, admin approval

### Marketplace

**Palco**:
A private suite inside a stadium, owned by one account. The product being
rented.
_Avoid_: box (in prose), suite (in prose), private box

**Listing**:
A palco offered for one event date at one price. Only verified owners can
create them.
_Avoid_: availability, published date, publication

**Rent request**:
A renter's request to book one listing, carrying event details and the
renter's history so the owner can decide.
_Avoid_: booking request, reservation request, solicitud (in code)

**Booking**:
A rent request that has been accepted and paid, locking the date.
_Avoid_: reservation, confirmed request

**Stadium**:
A venue that contains palcos.
_Avoid_: venue, arena

**Demo data**:
Stadiums, palcos and accounts created by the seed on an empty database, so
the site is never empty. Distinguishable from real data.
_Avoid_: seed accounts, test data, fixtures
