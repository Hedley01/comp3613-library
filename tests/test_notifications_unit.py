
"""Unit tests for notification messages and storage (requirements R5, R7, R15, R16)."""

from fakes import FakeNotificationStore
from app.services.notifications import NotificationService


BOOKING = {
    "preferred_date": "2099-03-15",
    "headcount": 25,
    "course_code": "COMP2000",
    "confirmation_code": "CONF-ABC12345",
}


def test_rejection_message_gives_reason_capacity_and_alternatives():
    text = NotificationService.rejected_message(
        BOOKING, "Workshop A", "slot is full", 30, 20,
        ["Workshop B", "Seminar Pod"]
    )

    assert "Workshop A on 2099-03-15" in text
    assert "25 students" in text
    assert "Reason: slot is full" in text
    assert "holds 30" in text
    assert "20 places" in text
    assert "Workshop B, Seminar Pod" in text


def test_rejection_message_says_when_no_alternative_exists():
    text = NotificationService.rejected_message(
        BOOKING, "Workshop A", "slot is full", 30, 30, []
    )

    assert "No other room has space" in text
    assert "Please try another date" in text


def test_rejection_message_includes_alternative_dates():
    text = NotificationService.rejected_message(
        BOOKING, "Workshop A", "slot is full", 30, 30, [],
        ["2099-03-16", "2099-03-17"]
    )

    assert "Dates with space in this room" in text
    assert "2099-03-16, 2099-03-17" in text


def test_displaced_message_tells_lecturer_what_to_do_next():
    text = NotificationService.displaced_message(
        BOOKING, "Workshop A", "a larger cohort took the places"
    )

    assert "released" in text
    assert "a larger cohort took the places" in text
    assert "resubmit" in text


def test_confirmation_message_includes_confirmation_code():
    text = NotificationService.confirmed_message(BOOKING, "Workshop A")

    assert "Workshop A on 2099-03-15" in text
    assert "CONF-ABC12345" in text
    assert "confirmed" in text


def test_cancellation_message_names_who_cancelled():
    text = NotificationService.cancelled_message(
        BOOKING, "Workshop A", "coordinator"
    )

    assert "cancelled by the coordinator" in text


def test_cancellation_message_includes_reason_and_alternatives():
    text = NotificationService.cancelled_message(
        BOOKING,
        "Workshop A",
        "coordinator",
        "room maintenance",
        ["Workshop B", "Seminar Pod"],
    )

    assert "Reason: room maintenance" in text
    assert "Workshop B, Seminar Pod" in text


def test_notifications_are_stored_per_user():
    store = FakeNotificationStore()
    service = NotificationService(store)

    service.send(3, 1, "confirmed", "hello", "2099-01-01T00:00:00+00:00")
    service.send(4, 2, "rejected", "sorry", "2099-01-01T00:00:01+00:00")

    assert [n["message"] for n in service.list_for_user(3)] == ["hello"]
    assert [n["message"] for n in service.list_for_user(4)] == ["sorry"]


def test_notification_store_returns_all_notification_details():
    store = FakeNotificationStore()
    service = NotificationService(store)

    result = service.send(
        3, 1, "confirmed", "Your booking is confirmed.",
        "2099-01-01T00:00:00+00:00"
    )

    assert result["user_id"] == 3
    assert result["booking_id"] == 1
    assert result["kind"] == "confirmed"
    assert result["message"] == "Your booking is confirmed."
    assert result["created_at"] == "2099-01-01T00:00:00+00:00"
