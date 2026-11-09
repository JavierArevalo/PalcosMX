"""
notifications.py
Outbound email — the rent-request lifecycle emails are sent by runner.py
(deliberately decoupled, see runner.py); the signup/resend confirmation
code is sent inline, synchronously, from auth.py, since it's needed right
away rather than on a polling schedule.

Uses Resend (https://resend.com). If RESEND_API_KEY isn't set, sends are
simulated (printed) instead of attempted, so local dev works without a
real account.
"""
import os

import resend

resend.api_key = os.environ.get("RESEND_API_KEY", "")
FROM_EMAIL = os.environ.get("RESEND_FROM_EMAIL", "Palcos <onboarding@resend.dev>")
APP_BASE_URL = os.environ.get("APP_BASE_URL", "http://localhost:5050").rstrip("/")


MESES = ["enero", "febrero", "marzo", "abril", "mayo", "junio", "julio",
         "agosto", "septiembre", "octubre", "noviembre", "diciembre"]


def _fecha(iso: str) -> str:
    """'2026-11-19' -> '19 de noviembre de 2026'; anything else unchanged."""
    try:
        y, m, d = (int(x) for x in str(iso)[:10].split("-"))
        return f"{d} de {MESES[m - 1]} de {y}"
    except (ValueError, IndexError):
        return str(iso)


def _palco(box) -> str:
    """How a palco is named in emails: its name, else its spot, else its id."""
    return box.description or box.location_in_stadium or box.id


def _send(to: str, subject: str, html: str) -> None:
    """Best-effort: never raises — a delivery failure shouldn't block the
    underlying booking action."""
    if not resend.api_key:
        print(f"[palcos] Simulated email to {to}: {subject}")
        return
    try:
        resend.Emails.send({"from": FROM_EMAIL, "to": to, "subject": subject, "html": html})
    except Exception as e:
        print(f"[palcos] Failed to send email to {to}: {e}")


def send_confirmation_code_email(user, code: str) -> None:
    """Signup (or resend): the 6-digit account confirmation code."""
    confirm_url = f"{APP_BASE_URL}/confirmar"
    _send(
        user.email,
        "Tu código de confirmación de Palcos",
        f"<p>Hola {user.name},</p>"
        f"<p>Tu código de confirmación es:</p>"
        f'<p style="font-size: 28px; font-weight: bold; letter-spacing: 6px;">{code}</p>'
        f'<p>Ingrésalo en la <a href="{confirm_url}">página de confirmación</a> '
        f"para activar tu cuenta.</p>",
    )


def send_password_reset_email(user, token: str) -> None:
    """Forgot password: a single-use link that expires in an hour. Without
    an email provider the link is printed so local dev can follow it."""
    reset_url = f"{APP_BASE_URL}/restablecer?token={token}"
    if not resend.api_key:
        print(f"[palcos] Simulated password reset link for {user.email}: {reset_url}")
    _send(
        user.email,
        "Restablece tu contraseña de Palcos",
        f"<p>Hola {user.name},</p>"
        f"<p>Recibimos una solicitud para restablecer la contraseña de tu cuenta.</p>"
        f'<p><a href="{reset_url}">Elegir una nueva contraseña</a></p>'
        f"<p>El enlace vence en 60 minutos y solo funciona una vez. "
        f"Si no fuiste tú, ignora este correo: tu contraseña no cambia.</p>",
    )


def send_new_request_email(owner, box, rent_request) -> None:
    """A renter just requested one of the owner's dates."""
    details = []
    if rent_request.event_type:
        details.append(f"<strong>Evento:</strong> {rent_request.event_type}")
    if rent_request.company:
        details.append(f"<strong>Empresa:</strong> {rent_request.company}")
    if rent_request.expected_guests is not None:
        guests = f"{rent_request.expected_guests}"
        if rent_request.max_guests is not None and rent_request.max_guests != rent_request.expected_guests:
            guests += f" (máx. {rent_request.max_guests})"
        details.append(f"<strong>Invitados:</strong> {guests}")
    if rent_request.needs_catering is not None:
        catering = ("Pide que le compartas opciones de catering" if rent_request.needs_catering
                    else "Lo resuelve por su cuenta")
        details.append(f"<strong>Catering:</strong> {catering}")
    details_html = (
        "<ul>" + "".join(f"<li>{d}</li>" for d in details) + "</ul>" if details else ""
    )
    note = f"<p>Mensaje del arrendatario: &ldquo;{rent_request.message}&rdquo;</p>" if rent_request.message else ""
    solicitudes_url = f"{APP_BASE_URL}/solicitudes"
    _send(
        owner.email,
        f"Nueva solicitud para tu palco — {_fecha(rent_request.date)}",
        f"<p>Hola {owner.name},</p>"
        f"<p>Tienes una nueva solicitud de renta para tu palco "
        f"({_palco(box)}) el <strong>{_fecha(rent_request.date)}</strong>, "
        f"por ${rent_request.price:,.0f} MXN.</p>"
        f"{details_html}"
        f"{note}"
        f'<p><a href="{solicitudes_url}">Ver la solicitud y responder</a> '
        f"(requiere iniciar sesión con tu cuenta de propietario).</p>",
    )


def send_response_reminder_email(owner, box, rent_request) -> None:
    """The owner's response window has passed and the request is still
    pending — one last nudge before it gets auto-rejected."""
    solicitudes_url = f"{APP_BASE_URL}/solicitudes"
    _send(
        owner.email,
        f"Acción requerida: solicitud pendiente — {_fecha(rent_request.date)}",
        f"<p>Hola {owner.name},</p>"
        f"<p>Sigue pendiente tu respuesta a la solicitud de renta de tu palco "
        f"({_palco(box)}) para el <strong>{_fecha(rent_request.date)}</strong>.</p>"
        f"<p>Tienes <strong>12 horas</strong> para "
        f'<a href="{solicitudes_url}">aceptarla o rechazarla</a> '
        f"antes de que se rechace automáticamente y el arrendatario pueda buscar otras opciones.</p>",
    )


def send_request_accepted_email(renter, box, rent_request) -> None:
    """The owner accepted the request — next step is payment."""
    mis_reservas_url = f"{APP_BASE_URL}/mis-reservas"
    _send(
        renter.email,
        f"¡Tu solicitud fue aceptada! — {_fecha(rent_request.date)}",
        f"<p>Hola {renter.name},</p>"
        f"<p>El propietario aceptó tu solicitud para el palco "
        f"({_palco(box)}) el <strong>{_fecha(rent_request.date)}</strong>, "
        f"por ${rent_request.price:,.0f} MXN.</p>"
        f'<p><a href="{mis_reservas_url}">Ve a Mis Reservas para pagar y confirmar</a> '
        f"antes del <strong>{_when((rent_request.payment or {}).get('pay_by'))}</strong>; "
        f"después de esa hora la aceptación vence y el palco se libera.</p>",
    )


def send_request_rejected_email(renter, box, rent_request) -> None:
    """The owner declined the request (or it lost out to another request
    for the same box/date) — let the renter know, with the reason if any."""
    explore_url = f"{APP_BASE_URL}/explorar"
    reason_html = f"<p>Motivo: {rent_request.reject_reason}</p>" if rent_request.reject_reason else ""
    _send(
        renter.email,
        f"Tu solicitud fue rechazada — {_fecha(rent_request.date)}",
        f"<p>Hola {renter.name},</p>"
        f"<p>El propietario rechazó tu solicitud para el palco "
        f"({_palco(box)}) el <strong>{_fecha(rent_request.date)}</strong>.</p>"
        f"{reason_html}"
        f'<p><a href="{explore_url}">Explora otros palcos disponibles</a> para esa fecha.</p>',
    )


def send_auto_rejected_email(renter, box, rent_request) -> None:
    """The owner didn't respond in time and the request was auto-rejected —
    let the renter know so they can look at other boxes."""
    explore_url = f"{APP_BASE_URL}/explorar"
    _send(
        renter.email,
        f"Tu solicitud no fue respondida a tiempo — {_fecha(rent_request.date)}",
        f"<p>Hola {renter.name},</p>"
        f"<p>El propietario no respondió a tiempo tu solicitud de renta para el "
        f"<strong>{_fecha(rent_request.date)}</strong>, así que la cancelamos automáticamente.</p>"
        f'<p><a href="{explore_url}">Explora otros palcos disponibles</a> para esa fecha.</p>',
    )


# ---------------------------------------------------------------------------
# Payment lifecycle (see payments.py for the rules these emails describe)
# ---------------------------------------------------------------------------

def _mxn(x) -> str:
    return f"${float(x or 0):,.2f} MXN"


def _day(iso: str | None) -> str:
    return (iso or "")[:10]


def send_reservation_paid_email(renter, box, rent_request) -> None:
    """The reservation fee is paid and the date is held; the balance will
    be charged automatically when the event is close."""
    pay = rent_request.payment or {}
    _send(
        renter.email,
        f"Reservación confirmada — {_fecha(rent_request.date)}",
        f"<p>Hola {renter.name},</p>"
        f"<p>Recibimos tu anticipo de <strong>{_mxn(pay.get('reservation_fee'))}</strong> y el palco "
        f"({_palco(box)}) queda reservado para el <strong>{_fecha(rent_request.date)}</strong>.</p>"
        f"<p>El saldo de <strong>{_mxn(pay.get('balance'))}</strong> se cobrará automáticamente a la misma "
        f"tarjeta el <strong>{_day(pay.get('balance_due_at'))}</strong>. Después de ese cobro retendremos "
        f"un depósito en garantía de {_mxn((pay.get('deposit') or {}).get('amount'))} que se libera tras el evento.</p>"
        f'<p>Puedes ver o cancelar la reserva en <a href="{APP_BASE_URL}/mis-reservas">Mis Reservas</a>.</p>',
    )


def send_balance_charged_email(renter, box, rent_request) -> None:
    pay = rent_request.payment or {}
    _send(
        renter.email,
        f"Saldo cobrado — tu palco está pagado — {_fecha(rent_request.date)}",
        f"<p>Hola {renter.name},</p>"
        f"<p>Cobramos el saldo de <strong>{_mxn(pay.get('balance'))}</strong> de tu reservación del "
        f"<strong>{_fecha(rent_request.date)}</strong>. Tu palco está completamente pagado.</p>"
        f'<p>Encuentra las instrucciones de acceso en <a href="{APP_BASE_URL}/mis-reservas">Mis Reservas</a>.</p>',
    )


def send_balance_failed_email(renter, box, rent_request) -> None:
    pay = rent_request.payment or {}
    _send(
        renter.email,
        f"Acción requerida: no pudimos cobrar el saldo — {_fecha(rent_request.date)}",
        f"<p>Hola {renter.name},</p>"
        f"<p>Intentamos cobrar el saldo de <strong>{_mxn(pay.get('balance'))}</strong> de tu reservación del "
        f"<strong>{_fecha(rent_request.date)}</strong> y la tarjeta fue rechazada.</p>"
        f'<p><a href="{APP_BASE_URL}/mis-reservas">Paga el saldo con otra tarjeta</a> antes del '
        f"<strong>{_day(pay.get('balance_deadline'))}</strong>; de lo contrario la reserva se cancela y "
        f"se retiene el anticipo.</p>",
    )


def send_booking_cancelled_email(renter, owner, box, rent_request, outcome: dict, cancelled_by: str) -> None:
    """Both sides hear about a cancellation; the renter also learns the refund."""
    when = rent_request.date
    where = _palco(box)
    if cancelled_by == "owner":
        renter_body = (f"<p>El propietario canceló tu reserva del palco ({where}) para el <strong>{when}</strong>.</p>"
                       f"<p>Te reembolsamos <strong>{_mxn(outcome['refund'])}</strong>, el total de lo pagado. "
                       f"Si había un depósito retenido, ya fue liberado.</p>")
        owner_body = (f"<p>Cancelaste la reserva de {renter.name} para el <strong>{when}</strong>. "
                      f"Se reembolsó todo lo pagado al arrendatario.</p>")
    else:
        why = "porque no se pudo cobrar el saldo a tiempo" if cancelled_by == "system" else ""
        pay = rent_request.payment or {}
        owed = (f"<p>Quedó pendiente un cargo de {_mxn(pay['penalty_owed'])} que no pudimos cobrar a tu tarjeta.</p>"
                if pay.get("penalty_owed") else "")
        renter_body = (f"<p>Tu reserva del palco ({where}) para el <strong>{when}</strong> quedó cancelada {why}.</p>"
                       f"<p>{outcome['text']} Reembolso: <strong>{_mxn(outcome['refund'])}</strong>; "
                       f"retenido: {_mxn(outcome['kept'])}.</p>{owed}")
        owner_body = (f"<p>La reserva de {renter.name} para el <strong>{when}</strong> fue cancelada {why}. "
                      f"La fecha vuelve a estar libre; publícala de nuevo si quieres rentarla.</p>")
    _send(renter.email, f"Reserva cancelada — {when}",
          f"<p>Hola {renter.name},</p>{renter_body}"
          f'<p><a href="{APP_BASE_URL}/explorar">Explora otros palcos</a>.</p>')
    _send(owner.email, f"Reserva cancelada — {when}",
          f"<p>Hola {owner.name},</p>{owner_body}"
          f'<p><a href="{APP_BASE_URL}/mis-palcos">Ir a Mis Palcos</a>.</p>')


def send_deposit_claimed_email(renter, box, rent_request, amount: float, reason: str) -> None:
    deposit = (rent_request.payment or {}).get("deposit") or {}
    evidence = "".join(f"<li>{e}</li>" for e in deposit.get("claim_evidence", []))
    _send(
        renter.email,
        f"Cargo al depósito en garantía — {_fecha(rent_request.date)}",
        f"<p>Hola {renter.name},</p>"
        f"<p>El propietario del palco ({_palco(box)}) reclamó "
        f"<strong>{_mxn(amount)}</strong> del depósito en garantía de tu visita del "
        f"<strong>{_fecha(rent_request.date)}</strong>.</p>"
        f"<p>Motivo: {reason}</p>"
        f"<p>Evidencia:</p><ul>{evidence}</ul>"
        f"<p>El resto del depósito, si lo hay, queda liberado. Si no estás de acuerdo, "
        f'<a href="{APP_BASE_URL}/mis-reservas">responde desde Mis Reservas</a> antes del '
        f"<strong>{_when(deposit.get('respond_by'))}</strong> y lo revisaremos.</p>",
    )


def send_deposit_claim_disputed_email(owner, renter, box, rent_request, message: str) -> None:
    deposit = (rent_request.payment or {}).get("deposit") or {}
    body = (f"<p>{renter.name} no está de acuerdo con la reclamación de {_mxn(deposit.get('captured_amount'))} "
            f"del depósito por el palco ({_palco(box)}) el <strong>{_fecha(rent_request.date)}</strong>.</p>"
            f"<p>Respuesta del arrendatario: &ldquo;{message}&rdquo;</p>"
            f"<p>Motivo original: {deposit.get('claim_reason')}</p>"
            f"<p>Reserva {rent_request.id}. PalcosMX revisará ambas versiones y decidirá el reembolso.</p>")
    _send(owner.email, f"Respuesta a tu reclamación de depósito — {_fecha(rent_request.date)}",
          f"<p>Hola {owner.name},</p>{body}")
    _admin(f"Reclamación de depósito disputada — reserva {rent_request.id}", body)


def send_dispute_alert_email(rent_request, dispute: dict) -> None:
    """A cardholder disputed a charge with their bank: the platform must
    answer in Stripe within the deadline, so alert it loudly."""
    _admin(
        f"Contracargo en Stripe — reserva {rent_request.id}",
        f"<p>Un cliente disputó un cargo de <strong>{_mxn(dispute['amount'])}</strong> "
        f"(motivo: {dispute.get('reason')}) sobre la reserva {rent_request.id} del "
        f"<strong>{_fecha(rent_request.date)}</strong>. Pago {dispute['intent_id']}, disputa {dispute['id']}.</p>"
        f"<p>Responde con evidencia desde el panel de Stripe antes de la fecha límite. "
        f"El pago al propietario queda congelado hasta que se resuelva.</p>",
    )


def _admin(subject: str, html: str) -> None:
    import payments
    if not payments.ADMIN_EMAIL:
        print(f"[palcos] (no PALCOS_ADMIN_EMAIL) {subject}")
        return
    _send(payments.ADMIN_EMAIL, subject, html)


def send_stranded_payment_refunded_email(renter, box, rent_request, amount: float, reason: str) -> None:
    why = ("el saldo ya se había cobrado a tu tarjeta" if reason == "balance_already_paid"
           else "el palco ya no estaba disponible para esa fecha")
    _send(
        renter.email,
        f"Pago reembolsado — {_fecha(rent_request.date)}",
        f"<p>Hola {renter.name},</p>"
        f"<p>Recibimos tu pago de <strong>{_mxn(amount)}</strong> por el palco "
        f"({_palco(box)}) el <strong>{_fecha(rent_request.date)}</strong>, pero {why}. "
        f"Te lo reembolsamos completo; tu banco puede tardar unos días en reflejarlo.</p>"
        f'<p><a href="{APP_BASE_URL}/mis-reservas">Ver Mis Reservas</a>.</p>',
    )


def _when(iso: str | None) -> str:
    """'2026-11-08 14:00' in Mexico City, from an ISO timestamp."""
    if not iso:
        return ""
    import datetime
    import payments
    return datetime.datetime.fromisoformat(iso).astimezone(payments.EVENT_TZ).strftime("%Y-%m-%d %H:%M")


def send_payment_reminder_email(renter, box, rent_request) -> None:
    _send(
        renter.email,
        f"Recuerda pagar tu palco — {_fecha(rent_request.date)}",
        f"<p>Hola {renter.name},</p>"
        f"<p>Tu solicitud para el palco ({_palco(box)}) el "
        f"<strong>{_fecha(rent_request.date)}</strong> sigue aceptada, pero vence el "
        f"<strong>{_when((rent_request.payment or {}).get('pay_by'))}</strong> si no la pagas.</p>"
        f'<p><a href="{APP_BASE_URL}/mis-reservas">Pagar ahora</a>.</p>',
    )


def send_acceptance_expired_email(renter, box, rent_request) -> None:
    _send(
        renter.email,
        f"Tu aceptación venció — {_fecha(rent_request.date)}",
        f"<p>Hola {renter.name},</p>"
        f"<p>No recibimos el pago de tu solicitud para el palco ({_palco(box)}) el "
        f"<strong>{_fecha(rent_request.date)}</strong> dentro del plazo, así que la fecha volvió a quedar libre.</p>"
        f'<p>Si todavía te interesa, <a href="{APP_BASE_URL}/explorar">vuelve a solicitarla</a>.</p>',
    )
