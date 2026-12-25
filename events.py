"""
events.py
What is on at each stadium, so an owner publishing a date sees the event
instead of typing it, and renters see "Clásico Nacional" rather than a
bare date. There is no free, reliable fixtures API for Liga MX, so this is
a hand-maintained calendar: update it when the schedule is published. Any
date not listed is simply unknown and the owner types the event.

Dates are ISO strings; stadiums are matched by name (see stadiums.py).
"""
from typing import Optional

# stadium name -> {date: event}
CALENDAR: dict[str, dict[str, str]] = {
    "Estadio Azteca": {
        "2026-11-21": "América vs Cruz Azul (Clásico Joven)",
        "2026-11-28": "América vs Chivas (Clásico Nacional)",
        "2026-12-05": "Liguilla, cuartos de final",
        "2026-12-12": "Liguilla, semifinal",
        "2026-12-19": "Liguilla, final de ida",
        "2027-01-30": "Concierto — gira internacional de pop",
    },
    "Estadio de Monterrey": {
        "2026-11-22": "Rayados vs Tigres (Clásico Regiomontano)",
        "2026-12-06": "Liguilla, cuartos de final",
        "2026-12-13": "Liguilla, semifinal",
    },
    "Estadio BBVA": {
        "2026-11-22": "Rayados vs Tigres (Clásico Regiomontano)",
        "2026-12-06": "Liguilla, cuartos de final",
    },
    "Estadio Jalisco": {
        "2026-11-20": "Atlas vs Chivas (Clásico Tapatío)",
        "2026-12-04": "Liguilla, cuartos de final",
    },
    "Estadio Akron": {
        "2026-11-27": "Chivas vs Pumas",
        "2026-12-11": "Liguilla, semifinal",
        "2027-02-13": "Festival de rock en español",
    },
    "Estadio Universitario": {
        "2026-11-29": "Tigres vs América",
        "2026-12-12": "Liguilla, semifinal",
    },
    "Arena Ciudad de México": {
        "2027-01-23": "Concierto — gira mundial de pop",
        "2027-02-06": "Concierto — rock alternativo",
        "2027-02-20": "Noche de comedia y música en vivo",
    },
    "Auditorio Telmex": {
        "2027-01-16": "Concierto — balada y pop en español",
        "2027-02-27": "Festival de música electrónica",
    },
}


def event_on(stadium_name: str, date: str) -> Optional[str]:
    return CALENDAR.get(stadium_name, {}).get(date)


def upcoming(stadium_name: str, from_date: str) -> list[dict]:
    """Events at a stadium from `from_date` on, oldest first."""
    return [{"date": d, "event": e} for d, e in sorted(CALENDAR.get(stadium_name, {}).items()) if d >= from_date]
