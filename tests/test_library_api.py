"""End-to-end tests through the real FastAPI app and database (Sprint 2).

They check the special feature (same-slot conflict resolution) and the key
requirements through the HTTP API, on top of the seeded data:
Workshop A holds 30 and already has an accepted booking of 20 students on
2099-03-15 (confirmation CONF-SEED01, owned by lecturer1).
"""

import pytest
from fastapi.testclient import TestClient

from app.main import app
from app.seed import seed

client = TestClient(app)

PASSWORDS = {
    "coord@example.com": "coord-dev",
    "admin@example.com": "admin-dev",
    "lecturer1@example.com": "lect-dev",
    "lecturer2@example.com": "lect-dev",
}
SLOT_DATE = "2099-03-15"
SEED_CODE = "CONF-SEED01"


@pytest.fixture(autouse=True)
def fresh_database():
    seed(reset=True)
    yield


def as_user(email):
    """Headers for a seeded account (looks the id up through the login endpoint)."""
    r = client.post("/api/auth/login", json={"email": email, "password": PASSWORDS[email]})
    return {"X-User-Id": str(r.json()["user"]["id"])}


COORD = "coord@example.com"
ADMIN = "admin@example.com"
ALICE = "lecturer1@example.com"
BOB = "lecturer2@example.com"


def room_id(name):
    rooms = client.get("/api/rooms").json()["rooms"]
    return next(r["id"] for r in rooms if r["name"] == name)


def booking_body(room_name="Workshop A", headcount=10, **overrides):
    body = {
        "room_id": room_id(room_name),
        "course_code": "COMP2000",
        "headcount": headcount,
        "preferred_date": SLOT_DATE,
        "resources": "projector",
    }
    body.update(overrides)
    return body


def request_booking(email, **kwargs):
    return client.post("/api/bookings", json=booking_body(**kwargs), headers=as_user(email))


def booking_status(booking_id):
    rows = client.get("/api/bookings").json()["bookings"]
    return next(b["status"] for b in rows if b["id"] == booking_id)


# ---- accepting and capacity -------------------------------------------------


def test_free_slot_is_accepted_and_confirmation_works():
    r = request_booking(BOB, room_name="Workshop B", headcount=10)
    assert r.status_code == 200
    booking = r.json()["booking"]
    assert booking["status"] == "accepted"
    confirmation = client.get(f"/api/confirmations/{booking['confirmation_code']}")
    assert confirmation.status_code == 200


def test_slot_can_be_shared_within_capacity():
    assert request_booking(BOB, headcount=10).status_code == 200  # 20 + 10 = 30


def test_overbooking_is_rejected():
    r = request_booking(BOB, headcount=15)  # 20 + 15 > 30
    assert r.status_code == 400
    assert "slot is full" in r.json()["detail"]


def test_request_larger_than_the_room_is_rejected_and_not_saved():
    before = len(client.get("/api/bookings").json()["bookings"])
    r = request_booking(BOB, room_name="Seminar Pod", headcount=13)
    assert r.status_code == 400
    assert "exceeds room capacity" in r.json()["detail"]
    assert len(client.get("/api/bookings").json()["bookings"]) == before


def test_incomplete_request_gets_clear_feedback():
    r = request_booking(BOB, course_code="", resources="", headcount=0, preferred_date="soon")
    assert r.status_code == 400
    for field in ("course_code", "resources", "headcount", "preferred_date"):
        assert field in r.json()["detail"]


# ---- the special feature: conflict resolution ---------------------------------


def test_larger_request_does_not_displace_without_an_override():
    r = request_booking(BOB, headcount=25)
    assert r.status_code == 400
    assert booking_status(1) == "accepted"
    assert client.get(f"/api/confirmations/{SEED_CODE}").status_code == 200


def test_rejected_conflict_is_kept_and_reported_with_the_rule():
    r = request_booking(BOB, headcount=25)
    assert r.json()["verdict"]["rule"] == "earlier_wins"
    assert booking_status(r.json()["booking_id"]) == "rejected"


def test_coordinator_override_displaces_the_smaller_cohort():
    rejected = request_booking(BOB, headcount=25).json()["booking_id"]

    r = client.post(f"/api/bookings/{rejected}/override-accept", headers=as_user(COORD))

    assert r.status_code == 200
    assert r.json()["booking"]["status"] == "accepted"
    assert r.json()["booking"]["override_used"] == 1
    assert r.json()["displaced"] == [1]
    assert booking_status(1) == "rejected"
    # the displaced booking can no longer be shown as a confirmation
    assert client.get(f"/api/confirmations/{SEED_CODE}").status_code == 404


def test_override_is_refused_when_the_request_is_not_larger():
    rejected = request_booking(BOB, headcount=20).json()["booking_id"]
    r = client.post(f"/api/bookings/{rejected}/override-accept", headers=as_user(COORD))
    assert r.status_code == 400
    assert booking_status(rejected) == "rejected"
    assert booking_status(1) == "accepted"


def test_lecturer_cannot_override():
    rejected = request_booking(BOB, headcount=25).json()["booking_id"]
    r = client.post(f"/api/bookings/{rejected}/override-accept", headers=as_user(BOB))
    assert r.status_code == 400
    assert booking_status(rejected) == "rejected"


def test_policy_changes_are_admin_only_and_validated():
    for email in (ALICE, COORD):
        r = client.put("/api/conflict-policy", json={"policy": "larger_cohort"}, headers=as_user(email))
        assert r.status_code == 403
    bad = client.put("/api/conflict-policy", json={"policy": "coin_flip"}, headers=as_user(ADMIN))
    assert bad.status_code == 400
    assert client.get("/api/conflict-policy").json()["active"] == "earlier_wins"


def test_conflict_decisions_are_recorded_for_staff():
    rejected = request_booking(BOB, headcount=25).json()["booking_id"]
    client.post(f"/api/bookings/{rejected}/override-accept", headers=as_user(COORD))

    r = client.get("/api/conflicts", headers=as_user(COORD))
    assert r.status_code == 200
    records = r.json()["conflicts"]
    assert [rec["outcome"] for rec in records] == ["rejected", "accepted"]
    assert records[-1]["rule_applied"] == "larger_cohort"
    assert records[-1]["override_used"] == 1
    assert client.get("/api/conflicts", headers=as_user(ALICE)).status_code == 403


# ---- notifications -----------------------------------------------------------


def test_losing_lecturer_is_told_the_outcome_and_the_reason():
    request_booking(BOB, headcount=15)
    r = client.get("/api/notifications", headers=as_user(BOB))
    assert r.status_code == 200
    messages = [n["message"] for n in r.json()["notifications"]]
    assert any("slot is full" in m and "Workshop A" in m for m in messages)


def test_displaced_lecturer_is_notified_and_notifications_are_private():
    rejected = request_booking(BOB, headcount=25).json()["booking_id"]
    client.post(f"/api/bookings/{rejected}/override-accept", headers=as_user(COORD))

    alice = client.get("/api/notifications", headers=as_user(ALICE)).json()["notifications"]
    assert any(n["kind"] == "displaced" for n in alice)
    bob = client.get("/api/notifications", headers=as_user(BOB)).json()["notifications"]
    assert not any(n["kind"] == "displaced" for n in bob)


# ---- cancelling --------------------------------------------------------------


def test_cancelled_booking_stops_working_as_a_confirmation_and_frees_the_slot():
    r = client.post("/api/bookings/1/cancel", headers=as_user(ALICE))
    assert r.status_code == 200
    assert client.get(f"/api/confirmations/{SEED_CODE}").status_code == 404
    assert request_booking(BOB, headcount=30).status_code == 200  # the places are free again


def test_lecturer_cannot_cancel_someone_elses_booking():
    r = client.post("/api/bookings/1/cancel", headers=as_user(BOB))
    assert r.status_code == 400
    assert booking_status(1) == "accepted"


def test_coordinator_cancellation_notifies_the_owner():
    client.post("/api/bookings/1/cancel", headers=as_user(COORD))
    alice = client.get("/api/notifications", headers=as_user(ALICE)).json()["notifications"]
    assert any(n["kind"] == "cancelled" for n in alice)


# ---- room administration -----------------------------------------------------


def test_admin_changes_a_room_capacity_and_it_applies_to_the_next_booking():
    pod = room_id("Seminar Pod")
    assert request_booking(BOB, room_name="Seminar Pod", headcount=15).status_code == 400
    r = client.put(f"/api/rooms/{pod}", json={"capacity": 20}, headers=as_user(ADMIN))
    assert r.status_code == 200
    assert request_booking(BOB, room_name="Seminar Pod", headcount=15).status_code == 200


def test_room_management_is_admin_only():
    r = client.post("/api/rooms", json={"name": "Studio", "capacity": 8}, headers=as_user(ALICE))
    assert r.status_code == 403
    r = client.post("/api/rooms", json={"name": "Studio", "capacity": 8}, headers=as_user(ADMIN))
    assert r.status_code == 200
    assert any(room["name"] == "Studio" for room in client.get("/api/rooms").json()["rooms"])

def test_admin_switches_to_the_strict_rule_and_an_override_is_refused():
    rejected = request_booking(BOB, headcount=25).json()["booking_id"]

    switched = client.put(
        "/api/conflict-policy", json={"policy": "strict_earlier_wins"}, headers=as_user(ADMIN)
    )
    assert switched.status_code == 200
    assert switched.json()["active"] == "strict_earlier_wins"

    r = client.post(f"/api/bookings/{rejected}/override-accept", headers=as_user(COORD))
    assert r.status_code == 400  # refused under the strict rule
    assert booking_status(1) == "accepted"  # nobody was displaced
    assert booking_status(rejected) == "rejected"

    client.put("/api/conflict-policy", json={"policy": "earlier_wins"}, headers=as_user(ADMIN))
    r = client.post(f"/api/bookings/{rejected}/override-accept", headers=as_user(COORD))
    assert r.status_code == 200  # the same override works under the default rule
    assert booking_status(1) == "rejected"
