"""
stadiums.py
The catalogue of stadiums owners can list a palco in. Owners can't create
stadiums (that would fill the list with duplicates and typos), so the
list is curated here and `ensure_stadiums()` adds any missing ones on
every start, including to a database that already has data. Names are
the identity: edit a name here and the old row stays.

Coordinates feed the map and "Cerca de mí".
"""
from sqlalchemy import select

from db import db_session
from models import Stadium

# (name, city, latitude, longitude) — Liga MX venues plus the big concert stadiums
# and two dedicated concert arenas (no football hosted there at all), so renters
# looking for a concert rather than a match have real inventory to find.
CATALOGUE = [
    ("Estadio Azteca", "Ciudad de México", 19.3029, -99.1505),
    ("Estadio Ciudad de los Deportes", "Ciudad de México", 19.3860, -99.1828),
    ("Estadio Olímpico Universitario", "Ciudad de México", 19.3325, -99.1927),
    ("Estadio de Monterrey", "Monterrey", 25.6693, -100.2442),
    ("Estadio Universitario", "San Nicolás de los Garza", 25.7239, -100.3117),
    ("Estadio Jalisco", "Guadalajara", 20.7014, -103.3396),
    ("Estadio Akron", "Zapopan", 20.6819, -103.4625),
    ("Estadio Cuauhtémoc", "Puebla", 19.0803, -98.1725),
    ("Estadio Hidalgo", "Pachuca", 20.1061, -98.7572),
    ("Estadio Nemesio Díez", "Toluca", 19.2878, -99.6666),
    ("Estadio Victoria", "Aguascalientes", 21.9153, -102.2920),
    ("Estadio León", "León", 21.1278, -101.6567),
    ("Estadio Corregidora", "Querétaro", 20.5636, -100.4432),
    ("Estadio Caliente", "Tijuana", 32.5000, -116.9850),
    ("Estadio TSM Corona", "Torreón", 25.5533, -103.4394),
    ("Estadio Alfonso Lastras", "San Luis Potosí", 22.1667, -100.9272),
    ("Estadio BBVA", "Guadalupe", 25.6693, -100.2442),
    ("Estadio Kraken", "Mazatlán", 23.2297, -106.3973),
    ("Estadio Ciudad de los Deportes (Béisbol)", "Ciudad de México", 19.3860, -99.1828),
    ("Arena Ciudad de México", "Cuautitlán Izcalli", 19.6334, -99.1960),
    ("Auditorio Telmex", "Zapopan", 20.6879, -103.4160),
]


def ensure_stadiums() -> int:
    """Insert every catalogue stadium that isn't in the database yet.
    Returns how many were added. Safe to run on every start."""
    existing = {name for name in db_session.scalars(select(Stadium.name))}
    added = 0
    for name, city, lat, lon in CATALOGUE:
        if name in existing:
            continue
        db_session.add(Stadium(name, city, lat, lon))
        added += 1
    if added:
        db_session.commit()
    return added
