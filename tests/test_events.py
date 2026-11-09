"""The stadium event calendar fills in listing descriptions."""
import app as palcos
import events
from tests.helpers import demo_owner


def test_known_event_names_a_listing_when_the_owner_leaves_it_blank(monkeypatch):
    owner, box_id = demo_owner(palcos.app)  # first stadium: Estadio Azteca
    monkeypatch.setitem(events.CALENDAR, "Estadio Azteca", {"2027-09-01": "Partido de prueba"})
    r = owner.post(f"/api/boxes/{box_id}/listings", json={"date": "2027-09-01", "price": 1000})
    assert r.status_code == 201 and r.get_json()["description"] == "Partido de prueba"
    r = owner.post(f"/api/boxes/{box_id}/listings", json={"date": "2027-09-02", "price": 1000})
    assert r.status_code == 201 and r.get_json()["description"] == ""
    r = owner.post(f"/api/boxes/{box_id}/listings", json={"date": "2027-09-01", "price": 1000, "description": "Mi evento"})
    assert r.status_code == 201 and r.get_json()["description"] == "Mi evento"


def test_events_endpoint_lists_upcoming_only(client, monkeypatch):
    stadium = client.get("/api/stadiums").get_json()[0]
    monkeypatch.setitem(events.CALENDAR, stadium["name"], {"2000-01-01": "Pasado", "2099-01-01": "Futuro"})
    body = client.get(f"/api/stadiums/{stadium['id']}/events").get_json()
    assert body == [{"date": "2099-01-01", "event": "Futuro"}]
    assert client.get("/api/stadiums/nope/events").status_code == 404
