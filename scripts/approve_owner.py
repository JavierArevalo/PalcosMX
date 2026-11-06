"""
scripts/approve_owner.py
Manual owner review for the single-account model: set an owner profile's
status by the account's email.

    uv run python scripts/approve_owner.py <email>                 # -> verified
    uv run python scripts/approve_owner.py <email> --reject         # -> rejected
    uv run python scripts/approve_owner.py <email> --status pending # any status
    uv run python scripts/approve_owner.py <email> --notes "Proof of access: ..."
    uv run python scripts/approve_owner.py <email> --show           # read only

The status is read from the database on every request (never cached in
the session), so the change takes effect on the user's next click.

It uses PALCOS_DATABASE_URL exactly like the app does. Only run it
locally or against a Neon branch unless the project owner asks otherwise:
pointed at production it changes who can publish on the live site.
"""
import argparse
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from db import db_session, DATABASE_URL  # noqa: E402
from models import OWNER_PROFILE_STATUSES  # noqa: E402
from booking_engine import BookingEngine  # noqa: E402


def _describe_target() -> str:
    """Name the database without leaking credentials."""
    if DATABASE_URL.startswith("sqlite"):
        return DATABASE_URL
    host = DATABASE_URL.split("@")[-1].split("/")[0]
    return f"postgres at {host}"


def main() -> int:
    parser = argparse.ArgumentParser(description="Approve, reject or inspect an owner profile.")
    parser.add_argument("email")
    group = parser.add_mutually_exclusive_group()
    group.add_argument("--reject", action="store_true", help="set status to rejected")
    group.add_argument("--status", choices=OWNER_PROFILE_STATUSES, help="set an explicit status")
    group.add_argument("--show", action="store_true", help="print the current status and exit")
    parser.add_argument("--notes", help="verification notes to store with the decision")
    args = parser.parse_args()

    engine = BookingEngine()
    user = engine.get_user_by_email(args.email.strip().lower()) or engine.get_user_by_email(args.email.strip())
    if user is None:
        print(f"No account with email {args.email} ({_describe_target()})", file=sys.stderr)
        return 1

    if args.show:
        status = user.owner_profile.status if user.owner_profile else "(no owner profile)"
        notes = (user.owner_profile.verification_notes or "") if user.owner_profile else ""
        print(f"{user.email}: {status}" + (f" — {notes}" if notes else ""))
        return 0

    if user.owner_profile is None and not (args.status or args.reject):
        # Approving someone who never started onboarding still makes sense
        # for the manual flow (e.g. an owner onboarded over the phone).
        print(f"{user.email} had no owner profile; creating one.")

    status = "rejected" if args.reject else (args.status or "verified")
    before = user.owner_profile.status if user.owner_profile else None
    engine.set_owner_status(user.id, status, args.notes)
    db_session.commit()
    print(f"{user.email}: {before or '(none)'} -> {status} ({_describe_target()})")
    return 0


if __name__ == "__main__":
    sys.exit(main())
