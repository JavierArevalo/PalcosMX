"""
runner.py
Background job for the rent-request lifecycle. Decoupled from the web
process on purpose — app.py only writes requests; this is what notices
them and acts. Does ONE pass per invocation; run it on a schedule (cron,
a hosted scheduled job, or a simple loop) rather than embedding its own
sleep loop here.

Each pass, in order:
  1. Email the owner of any pending request they haven't been notified
     about yet (owner_notified_at IS NULL).
  2. Send a one-time reminder for any pending request past its
     respond_by deadline (3 days after it was sent, or 7 days before the
     event if that's sooner) that hasn't been reminded yet.
  3. Auto-reject any pending request whose reminder was sent 12+ hours
     ago with still no owner decision, and tell the renter so they can
     look at other boxes.
  4. Remind renters of an accepted request halfway to its pay-by time,
     and expire (reject) acceptances still unpaid past it.
  5. Charge the balance of reserved bookings whose balance_due_at has
     passed (the event is now inside the reservation window), retrying
     declined cards on every pass until the deadline.
  5. Cancel reserved bookings still unpaid past balance_deadline (the
     reservation fee is kept, per policy).
  6. Place deposit holds two days before the event on paid bookings
     (retrying declined cards until the event starts).
  7. Release deposit holds a couple of days after the event unless the
     owner claimed them.

Run:
    uv run python runner.py
"""
import datetime

from db import db_session, init_db
from models import RentRequest
from booking_engine import BookingEngine
import notifications
import payments

AUTO_REJECT_GRACE = datetime.timedelta(hours=12)
AUTO_REJECT_REASON = "No response from the owner within the required window."

engine = BookingEngine()


def _now_iso() -> str:
    return payments.now().isoformat()  # one clock for every money rule (tests pin it)


def notify_new_requests() -> int:
    pending = db_session.query(RentRequest).filter(
        RentRequest.status == "pending",
        RentRequest.owner_notified_at.is_(None),
    ).all()
    for r in pending:
        box = engine._get_box(r.box_id)
        owner = engine._get_user(box.owner_id)
        notifications.send_new_request_email(owner, box, r)
        r.owner_notified_at = _now_iso()
    if pending:
        db_session.commit()
    return len(pending)


def send_reminders() -> int:
    now = _now_iso()
    overdue = db_session.query(RentRequest).filter(
        RentRequest.status == "pending",
        RentRequest.reminder_sent_at.is_(None),
        RentRequest.respond_by.is_not(None),
        RentRequest.respond_by <= now,
    ).all()
    for r in overdue:
        box = engine._get_box(r.box_id)
        owner = engine._get_user(box.owner_id)
        notifications.send_response_reminder_email(owner, box, r)
        r.reminder_sent_at = now
    if overdue:
        db_session.commit()
    return len(overdue)


def auto_reject_stale() -> int:
    cutoff = (payments.now() - AUTO_REJECT_GRACE).isoformat()
    stale = db_session.query(RentRequest).filter(
        RentRequest.status == "pending",
        RentRequest.reminder_sent_at.is_not(None),
        RentRequest.reminder_sent_at <= cutoff,
    ).all()
    for r in stale:
        box = engine._get_box(r.box_id)
        renter = engine._get_user(r.renter_id)
        engine.reject_booking(r.id, reason=AUTO_REJECT_REASON)
        notifications.send_auto_rejected_email(renter, box, r)
    if stale:
        db_session.commit()
    return len(stale)


def _accepted() -> list[RentRequest]:
    return db_session.query(RentRequest).filter(RentRequest.status == "accepted").all()


def remind_unpaid_acceptances() -> int:
    """Halfway to pay_by, one reminder."""
    now = payments.now()
    due = []
    for r in _accepted():
        pay = r.payment or {}
        if not pay.get("pay_by") or pay.get("pay_reminder_sent_at"):
            continue
        pay_by = datetime.datetime.fromisoformat(pay["pay_by"])
        accepted_at = pay_by - datetime.timedelta(hours=payments.PAY_WINDOW_HOURS)
        if now >= accepted_at + (pay_by - accepted_at) / 2:
            due.append(r)
    for r in due:
        box = engine._get_box(r.box_id)
        notifications.send_payment_reminder_email(engine._get_user(r.renter_id), box, r)
        r.payment = {**r.payment, "pay_reminder_sent_at": now.isoformat()}
    if due:
        db_session.commit()
    return len(due)


def expire_unpaid_acceptances() -> int:
    now = _now_iso()
    overdue = [r for r in _accepted()
               if (r.payment or {}).get("pay_by") and r.payment["pay_by"] <= now
               and not (r.payment or {}).get("checkout_session_id")]
    for r in overdue:
        engine.expire_acceptance(r.id)
    if overdue:
        db_session.commit()
    return len(overdue)


def _reserved() -> list[RentRequest]:
    return db_session.query(RentRequest).filter(RentRequest.status == "reserved").all()


def collect_balances() -> int:
    """Balance due: charge the saved card (payments.collect_balance)."""
    now = _now_iso()
    due = [r for r in _reserved()
           if (r.payment or {}).get("balance_status") in ("scheduled", "action_required")
           and (r.payment or {}).get("balance_due_at") and r.payment["balance_due_at"] <= now]
    for r in due:
        try:
            engine.collect_balance(r.id)
        except payments.PaymentError as e:
            print(f"[palcos-runner] balance for {r.id} not collected: {e}")
    if due:
        db_session.commit()
    return len(due)


def cancel_unpaid_balances() -> int:
    """Past the deadline with the balance still unpaid: the booking is
    cancelled and the reservation fee kept."""
    now = _now_iso()
    overdue = [r for r in _reserved()
               if (r.payment or {}).get("balance_status") == "action_required"
               and (r.payment or {}).get("balance_deadline") and r.payment["balance_deadline"] <= now]
    for r in overdue:
        engine.cancel_booking(r.id, "system", "No se pudo cobrar el saldo antes de la fecha límite.")
    if overdue:
        db_session.commit()
    return len(overdue)


def hold_deposits() -> int:
    """Deposit holds are placed DEPOSIT_HOLD_DAYS_BEFORE the event so they
    don't expire before the owner can claim them."""
    now = payments.now()
    due = [r for r in db_session.query(RentRequest).filter(RentRequest.status.in_(["paid", "completed"])).all()
           if ((r.payment or {}).get("deposit") or {}).get("status") == "pending"
           and payments.deposit_hold_due(r.date) <= now < payments.event_start(r.date)]
    for r in due:
        engine.hold_deposit(r.id)
    if due:
        db_session.commit()
    return len(due)


def release_deposits() -> int:
    """Unclaimed deposit holds are released DEPOSIT_RELEASE_DAYS after the event."""
    cutoff = payments.now() - datetime.timedelta(days=payments.DEPOSIT_RELEASE_DAYS)
    done = db_session.query(RentRequest).filter(RentRequest.status.in_(["paid", "completed"])).all()
    to_release = [r for r in done
                  if ((r.payment or {}).get("deposit") or {}).get("status") == "authorized"
                  and payments.event_start(r.date) <= cutoff]
    for r in to_release:
        try:
            engine.release_deposit(r.id)
        except payments.PaymentError as e:
            print(f"[palcos-runner] deposit for {r.id} not released: {e}")
    if to_release:
        db_session.commit()
    return len(to_release)


def run_once() -> dict:
    return {
        "notified": notify_new_requests(),
        "reminded": send_reminders(),
        "auto_rejected": auto_reject_stale(),
        "payment_reminders": remind_unpaid_acceptances(),
        "acceptances_expired": expire_unpaid_acceptances(),
        "balances_charged": collect_balances(),
        "balances_cancelled": cancel_unpaid_balances(),
        "deposits_held": hold_deposits(),
        "deposits_released": release_deposits(),
    }


if __name__ == "__main__":
    init_db()
    result = run_once()
    print("[palcos-runner] " + " ".join(f"{k}={v}" for k, v in result.items()))
