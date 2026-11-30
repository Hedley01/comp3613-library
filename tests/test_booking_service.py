"""Service-level tests for the booking rules (requirements R2 to R5, R7, R9, R12,
R15, R23 to R25 and NFR2). They run against in-memory fakes, so they need no
database. The real SQL repositories are covered by tests/test_library_api.py."""

import threading

from fakes import ADMIN, ALICE, BOB, COORDINATOR, SLOT_DATE, book, make_service
from app.services.booking_service import validate_request


# ---- validation (R23) -------------------------------------------------------


def test_validate_request_accepts_a_complete_request():
    assert validate_request(
        course_code="COMP3613", headcount=10, preferred_date="2099-03-15", resources="projector"
    ) == {}


def test_validate_request_names_every_bad_field():
    errors = validate_request(
        course_code=" ", headcount=0, preferred_date="15/03/2099", resources=""
    )
    assert set(errors) == {"course_code", "resources", "headcount", "preferred_date"}


def test_incomplete_request_is_rejected_with_clear_feedback_and_not_saved():
    service, fakes = make_service()
    result = service.request_booking(
        ALICE, room_id=1, course_code="", headcount=10,
        preferred_date=SLOT_DATE, resources="",
    )
    assert result["ok"] is False
    assert "course_code" in result["error"] and "resources" in result["error"]
    assert fakes.bookings.rows == {}


def test_only_lecturers_can_request_bookings():
    service, _ = make_service()
    assert book(service, COORDINATOR, 10)["ok"] is False


# ---- accepting and capacity (R2, R3, R7) ------------------------------------


def test_free_slot_is_accepted_with_a_confirmation_code_and_notification():
    service, fakes = make_service()
    result = book(service, ALICE, 20)
    assert result["ok"] is True
    booking = result["booking"]
    assert booking["status"] == "accepted"
    assert booking["confirmation_code"].startswith("CONF-")
    assert booking["override_used"] == 0
    assert [n["kind"] for n in fakes.notification_store.rows] == ["confirmed"]
    assert fakes.records.rows == []  # no conflict, so no conflict record


def test_two_bookings_can_share_a_slot_within_capacity():
    service, _ = make_service()
    assert book(service, ALICE, 20)["ok"]
    assert book(service, BOB, 10)["ok"]  # 30 of 30


def test_overbooking_is_rejected():
    # Starter defect: 25 booked + 10 requested was accepted.
    service, _ = make_service()
    assert book(service, ALICE, 25)["ok"]
    result = book(service, BOB, 10)
    assert result["ok"] is False
    assert "slot is full" in result["error"]


def test_request_larger_than_the_room_is_rejected_and_not_saved():
    service, fakes = make_service()
    result = book(service, ALICE, 13, room_id=3)  # Seminar Pod holds 12
    assert result["ok"] is False
    assert "exceeds room capacity" in result["error"]
    assert fakes.bookings.rows == {}


def test_room_without_a_capacity_defaults_to_30():
    service, _ = make_service()
    assert book(service, ALICE, 30, room_id=2)["ok"]
    assert book(service, BOB, 1, room_id=2)["ok"] is False


def test_unknown_room_is_reported():
    service, _ = make_service()
    assert book(service, ALICE, 10, room_id=99)["error"] == "room not found"


# ---- conflicts: rejection is kept, notified and audited (R5, R10, R16, R25) -----


def test_conflict_rejection_is_saved_notified_and_recorded():
    service, fakes = make_service()
    assert book(service, ALICE, 25)["ok"]
    result = book(service, BOB, 10)

    rejected = fakes.bookings.rows[result["booking_id"]]
    assert rejected["status"] == "rejected"
    assert rejected["confirmation_code"] is None

    note = fakes.notification_store.rows[-1]
    assert note["user_id"] == BOB and note["kind"] == "rejected"
    assert "slot is full" in note["message"]
    assert "capacity" in note["message"] or "holds 30" in note["message"]
    assert "Workshop B" in note["message"]  # suggested alternative room

    record = fakes.records.rows[-1]
    assert record["outcome"] == "rejected"
    assert record["rule_applied"] == "earlier_wins"
    assert record["override_used"] == 0
    assert record["competing_ids"] == "1"


def test_no_alternative_is_suggested_when_no_other_room_has_space():
    service, fakes = make_service()
    assert book(service, ALICE, 12, room_id=3)["ok"]
    assert book(service, ALICE, 30, room_id=1)["ok"]
    assert book(service, ALICE, 30, room_id=2)["ok"]
    result = book(service, BOB, 5, room_id=3)  # Seminar Pod is full, and so are the others
    assert result["ok"] is False
    assert "No other room has space" in fakes.notification_store.rows[-1]["message"]


# ---- the coordinator override (R11, R12) ------------------------------------


def _alice_then_bobs_larger_request(service):
    assert book(service, ALICE, 20)["ok"]
    result = book(service, BOB, 25)
    assert result["ok"] is False
    return result["booking_id"]


def test_larger_request_does_not_displace_without_an_override():
    service, fakes = make_service()
    _alice_then_bobs_larger_request(service)
    assert fakes.bookings.rows[1]["status"] == "accepted"


def test_coordinator_override_displaces_the_smaller_cohort():
    service, fakes = make_service()
    bob_booking = _alice_then_bobs_larger_request(service)

    result = service.coordinator_override_accept(COORDINATOR, bob_booking)

    assert result["ok"] is True
    assert result["displaced"] == [1]
    assert fakes.bookings.rows[bob_booking]["status"] == "accepted"
    assert fakes.bookings.rows[bob_booking]["override_used"] == 1
    assert fakes.bookings.rows[1]["status"] == "rejected"

    record = fakes.records.rows[-1]
    assert record["outcome"] == "accepted"
    assert record["rule_applied"] == "larger_cohort"
    assert record["override_used"] == 1
    assert record["displaced_ids"] == "1"
    assert record["decided_by"] == COORDINATOR

    kinds = {(n["user_id"], n["kind"]) for n in fakes.notification_store.rows}
    assert (ALICE, "displaced") in kinds and (BOB, "approved") in kinds


def test_displaced_booking_no_longer_works_as_a_confirmation():
    service, fakes = make_service()
    code = fakes.bookings.rows[book(service, ALICE, 20)["booking"]["id"]]["confirmation_code"]
    bob_booking = book(service, BOB, 25)["booking_id"]
    service.coordinator_override_accept(COORDINATOR, bob_booking)
    assert service.get_confirmation(code)["ok"] is False


def test_override_is_refused_when_the_request_is_not_larger():
    service, fakes = make_service()
    assert book(service, ALICE, 20)["ok"]
    bob_booking = book(service, BOB, 20)["booking_id"]
    result = service.coordinator_override_accept(COORDINATOR, bob_booking)
    assert result["ok"] is False
    assert fakes.bookings.rows[bob_booking]["status"] == "rejected"
    assert fakes.bookings.rows[1]["status"] == "accepted"
    assert fakes.records.rows[-1]["outcome"] == "rejected"  # the refusal is audited


def test_lecturers_cannot_override():
    service, _ = make_service()
    bob_booking = _alice_then_bobs_larger_request(service)
    result = service.coordinator_override_accept(BOB, bob_booking)
    assert result["ok"] is False and result["code"] == "forbidden"


def test_cancelled_booking_cannot_be_reinstated_by_an_override():
    service, _ = make_service()
    bob_booking = _alice_then_bobs_larger_request(service)
    assert service.cancel_booking(BOB, bob_booking)["ok"]
    result = service.coordinator_override_accept(COORDINATOR, bob_booking)
    assert result["ok"] is False and "cancelled" in result["error"]


def test_accepted_booking_cannot_be_overridden_again():
    service, _ = make_service()
    booking_id = book(service, ALICE, 20)["booking"]["id"]
    assert service.coordinator_override_accept(COORDINATOR, booking_id)["ok"] is False


def test_override_never_exceeds_capacity():
    service, fakes = make_service()
    assert book(service, ALICE, 20)["ok"]
    assert book(service, BOB, 10)["ok"]  # 30 of 30 booked
    extra = book(service, ALICE, 5)["booking_id"]
    service.coordinator_override_accept(COORDINATOR, extra)  # not larger, so refused
    active = [r for r in fakes.bookings.rows.values() if r["status"] == "accepted"]
    assert sum(r["headcount"] for r in active) <= 30


# ---- configurable rule (R4, R9) ---------------------------------------------



def test_admin_can_switch_the_policy_and_the_outcome_changes():
    service, _ = make_service()
    assert book(service, ALICE, 20)["ok"]
    assert book(service, BOB, 25)["ok"] is False  # earlier_wins

    switched = service.set_conflict_policy(ADMIN, "larger_cohort")
    assert switched["ok"] and switched["active"] == "larger_cohort"

    other, _ = make_service()
    other.set_conflict_policy(ADMIN, "larger_cohort")
    assert book(other, ALICE, 20)["ok"]

    # The larger cohort cannot displace an existing booking without approval.
    result = book(other, BOB, 25)
    assert result["ok"] is False

    # A coordinator can explicitly approve the displacement.
    booking_id = result["booking_id"]
    approved = other.coordinator_override_accept(COORDINATOR, booking_id)

    assert approved["ok"] is True
    assert approved["booking"]["override_used"] == 1
    assert approved["displaced"] == [1]



def test_only_an_admin_can_switch_the_policy():
    service, _ = make_service()
    for user in (ALICE, COORDINATOR):
        result = service.set_conflict_policy(user, "larger_cohort")
        assert result["ok"] is False and result["code"] == "forbidden"
    assert service.get_conflict_policy()["active"] == "earlier_wins"


def test_unknown_policy_is_refused():
    service, _ = make_service()
    result = service.set_conflict_policy(ADMIN, "coin_flip")
    assert result["ok"] is False and "coin_flip" in result["error"]


# ---- cancelling (R15, R18, R24) ---------------------------------------------


def test_lecturer_can_cancel_own_booking_and_it_frees_the_slot():
    service, fakes = make_service()
    booking = book(service, ALICE, 30)["booking"]
    assert book(service, BOB, 10)["ok"] is False
    assert service.cancel_booking(ALICE, booking["id"])["ok"]
    assert service.get_confirmation(booking["confirmation_code"])["ok"] is False
    assert book(service, BOB, 30)["ok"] is True  # the freed places can be booked


def test_lecturer_cannot_cancel_someone_elses_booking():
    service, _ = make_service()
    booking_id = book(service, ALICE, 10)["booking"]["id"]
    result = service.cancel_booking(BOB, booking_id)
    assert result["ok"] is False and result["code"] == "forbidden"


def test_coordinator_cancellation_notifies_the_lecturer():
    service, fakes = make_service()
    booking_id = book(service, ALICE, 10)["booking"]["id"]
    assert service.cancel_booking(COORDINATOR, booking_id)["ok"]
    note = fakes.notification_store.rows[-1]
    assert note["user_id"] == ALICE and note["kind"] == "cancelled"


def test_cancelling_twice_is_refused():
    service, _ = make_service()
    booking_id = book(service, ALICE, 10)["booking"]["id"]
    assert service.cancel_booking(ALICE, booking_id)["ok"]
    assert service.cancel_booking(ALICE, booking_id)["ok"] is False


def test_confirmation_lookup_returns_only_accepted_bookings():
    service, _ = make_service()
    code = book(service, ALICE, 10)["booking"]["confirmation_code"]
    assert service.get_confirmation(code)["ok"] is True
    assert service.get_confirmation("CONF-NOPE")["ok"] is False


# ---- visibility (R10, R25) ---------------------------------------------------


def test_notifications_are_private_to_each_user():
    service, _ = make_service()
    assert book(service, ALICE, 25)["ok"]
    assert book(service, BOB, 10)["ok"] is False
    alice = service.list_notifications(ALICE)["notifications"]
    bob = service.list_notifications(BOB)["notifications"]
    assert {n["kind"] for n in alice} == {"confirmed"}
    assert {n["kind"] for n in bob} == {"rejected"}


def test_only_staff_can_read_the_conflict_audit():
    service, _ = make_service()
    book(service, ALICE, 25)
    book(service, BOB, 10)
    assert service.list_conflicts(ALICE)["code"] == "forbidden"
    records = service.list_conflicts(COORDINATOR)["conflicts"]
    assert len(records) == 1 and records[0]["rule_applied"] == "earlier_wins"


# ---- simultaneous requests (NFR2) -------------------------------------------


def test_simultaneous_requests_never_overbook_a_slot():
    # list_for_slot sleeps, which would let two unprotected requests both see an
    # empty slot. The service lock must make them take turns.
    service, fakes = make_service(delay=0.05)
    outcomes = []

    def attempt(lecturer):
        outcomes.append(book(service, lecturer, 20)["ok"])

    threads = [threading.Thread(target=attempt, args=(u,)) for u in (ALICE, BOB)]
    for t in threads:
        t.start()
    for t in threads:
        t.join()

    accepted = [r for r in fakes.bookings.rows.values() if r["status"] == "accepted"]
    assert sorted(outcomes) == [False, True]
    assert sum(r["headcount"] for r in accepted) <= 30


# ---- room administration (R6) -------------------------------------------------


def test_admin_can_add_a_room_and_it_can_be_booked():
    service, _ = make_service()
    result = service.create_room(ADMIN, name="Studio", capacity=8)
    assert result["ok"] and result["room"]["capacity"] == 8
    assert book(service, ALICE, 8, room_id=result["room"]["id"])["ok"]
    assert book(service, BOB, 1, room_id=result["room"]["id"])["ok"] is False


def test_room_names_must_be_new_and_capacity_positive():
    service, _ = make_service()
    assert service.create_room(ADMIN, name="workshop a", capacity=5)["ok"] is False
    assert service.create_room(ADMIN, name="Studio", capacity=0)["ok"] is False
    assert service.create_room(ADMIN, name="  ")["ok"] is False


def test_capacity_change_applies_to_the_next_booking_check():
    service, _ = make_service()
    assert book(service, ALICE, 15, room_id=3)["ok"] is False  # Seminar Pod holds 12
    assert service.update_room_capacity(ADMIN, 3, 20)["ok"]
    assert book(service, ALICE, 15, room_id=3)["ok"] is True


def test_only_an_admin_can_manage_rooms():
    service, _ = make_service()
    for user in (ALICE, COORDINATOR):
        assert service.create_room(user, name="Studio")["code"] == "forbidden"
        assert service.update_room_capacity(user, 3, 20)["code"] == "forbidden"
    assert service.update_room_capacity(ADMIN, 99, 20)["code"] == "not_found"
    assert service.update_room_capacity(ADMIN, 3, -1)["ok"] is False
