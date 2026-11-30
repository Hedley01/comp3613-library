"""In-memory stand-ins for the repositories, so the booking rules can be tested fast
and without a database. They mirror the methods of the real SQL repositories."""

from __future__ import annotations

import itertools
import threading
import time
from typing import Any

from app.services.booking_service import BookingService
from app.services.conflicts import ConflictPolicy
from app.services.notifications import NotificationService

USERS = {
    1: {"id": 1, "role": "coordinator", "display_name": "Library Coordinator"},
    2: {"id": 2, "role": "admin", "display_name": "Library Admin"},
    3: {"id": 3, "role": "lecturer", "display_name": "Dr. Alice"},
    4: {"id": 4, "role": "lecturer", "display_name": "Dr. Bob"},
}
COORDINATOR, ADMIN, ALICE, BOB = 1, 2, 3, 4
SLOT_DATE = "2099-03-15"


class FakeBookingRepository:
    def __init__(self, delay: float = 0.0) -> None:
        self.rows: dict[int, dict[str, Any]] = {}
        self._ids = itertools.count(1)
        self.delay = delay  # widens the race window in the concurrency test

    def get(self, booking_id):
        row = self.rows.get(booking_id)
        return dict(row) if row else None

    def get_by_confirmation_code(self, code):
        for row in self.rows.values():
            if row.get("confirmation_code") == code:
                return dict(row)
        return None

    def list(self, *, room_id=None, date=None):
        return [
            dict(r)
            for r in self.rows.values()
            if (room_id is None or r["room_id"] == room_id)
            and (date is None or r["preferred_date"] == date)
        ]

    def list_for_slot(self, room_id, date, exclude_id=None):
        rows = [
            dict(r)
            for r in self.rows.values()
            if r["room_id"] == room_id
            and r["preferred_date"] == date
            and r["id"] != exclude_id
        ]
        if self.delay:
            time.sleep(self.delay)
        return rows

    def add(self, data):
        row = {**data, "id": next(self._ids)}
        self.rows[row["id"]] = row
        return dict(row)

    def update(self, booking_id, **fields):
        row = self.rows.get(booking_id)
        if row is None:
            return None
        row.update(fields)
        return dict(row)


class FakeRoomRepository:
    def __init__(self) -> None:
        self.rows = [
            {"id": 1, "name": "Workshop A", "capacity": 30},
            {"id": 2, "name": "Workshop B", "capacity": None},
            {"id": 3, "name": "Seminar Pod", "capacity": 12},
        ]

    def get(self, room_id, lock=False):
        for row in self.rows:
            if row["id"] == room_id:
                return dict(row)
        return None

    def list(self):
        return [dict(r) for r in self.rows]

    def add(self, data):
        row = {**data, "id": max(r["id"] for r in self.rows) + 1}
        self.rows.append(row)
        return dict(row)

    def update(self, room_id, **fields):
        for row in self.rows:
            if row["id"] == room_id:
                row.update(fields)
                return dict(row)
        return None


class FakeRecordRepository:
    def __init__(self) -> None:
        self.rows: list[dict[str, Any]] = []

    def add(self, data):
        row = {**data, "id": len(self.rows) + 1}
        self.rows.append(row)
        return dict(row)

    def list(self, *, room_id=None, date=None):
        return [
            dict(r)
            for r in self.rows
            if (room_id is None or r["room_id"] == room_id)
            and (date is None or r["preferred_date"] == date)
        ]


class FakeNotificationStore:
    def __init__(self) -> None:
        self.rows: list[dict[str, Any]] = []

    def add(self, *, user_id, booking_id, kind, message, created_at):
        row = {
            "id": len(self.rows) + 1,
            "user_id": user_id,
            "booking_id": booking_id,
            "kind": kind,
            "message": message,
            "created_at": created_at,
        }
        self.rows.append(row)
        return dict(row)

    def list_for_user(self, user_id):
        return [dict(r) for r in self.rows if r["user_id"] == user_id]


class FakePolicyStore:
    def __init__(self) -> None:
        self.name: str | None = None

    def get_policy(self):
        return self.name

    def set_policy(self, name):
        self.name = name


def make_service(delay: float = 0.0):
    """Build a BookingService wired to fakes. Returns (service, fakes namespace)."""
    clock = itertools.count(1)

    def now() -> str:  # strictly increasing timestamps keep booking order stable
        n = next(clock)
        return f"2099-01-01T{n // 3600:02d}:{(n // 60) % 60:02d}:{n % 60:02d}+00:00"

    class Fakes:
        pass

    fakes = Fakes()
    fakes.bookings = FakeBookingRepository(delay=delay)
    fakes.rooms = FakeRoomRepository()
    fakes.records = FakeRecordRepository()
    fakes.notification_store = FakeNotificationStore()
    fakes.policy_store = FakePolicyStore()

    service = BookingService(
        bookings=fakes.bookings,
        rooms=fakes.rooms,
        records=fakes.records,
        notifications=NotificationService(fakes.notification_store),
        policy=ConflictPolicy(fakes.policy_store),
        get_user=lambda uid: USERS.get(uid),
        commit=lambda: None,
        lock=threading.Lock(),
        now=now,
    )
    return service, fakes


def book(service, lecturer_id, headcount, *, room_id=1, date=SLOT_DATE, course="COMP3613"):
    """Shortcut for a valid booking request."""
    return service.request_booking(
        lecturer_id,
        room_id=room_id,
        course_code=course,
        headcount=headcount,
        preferred_date=date,
        resources="projector",
    )
