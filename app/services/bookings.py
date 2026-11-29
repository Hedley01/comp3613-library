"""Booking flows for the API layer.

Thin wiring: each function opens a database session, builds a ``BookingService``
with the SQL repositories, and delegates. The rules live in
``booking_service.py`` and ``conflicts.py``.
"""

from __future__ import annotations

import threading
from typing import Any

from sqlmodel import Session

from app.database import engine
from app.repositories.booking import BookingRepository
from app.repositories.conflict import ConflictRecordRepository, PolicySettingRepository
from app.repositories.notification import NotificationRepository
from app.repositories.room import RoomRepository
from app.services.booking_service import BookingService
from app.services.conflicts import ConflictPolicy
from app.services.library_auth import get_user
from app.services.notifications import NotificationService

# One lock per process serialises booking changes. On Postgres the room row is
# also locked (FOR UPDATE), which protects against several workers.
_BOOKING_LOCK = threading.Lock()


def _service(session: Session) -> BookingService:
    return BookingService(
        bookings=BookingRepository(session),
        rooms=RoomRepository(session),
        records=ConflictRecordRepository(session),
        notifications=NotificationService(NotificationRepository(session)),
        policy=ConflictPolicy(PolicySettingRepository(session)),
        get_user=get_user,
        commit=session.commit,
        lock=_BOOKING_LOCK,
    )


def list_rooms() -> list[dict[str, Any]]:
    with Session(engine) as session:
        return _service(session).list_rooms()


def list_bookings(
    *, room_id: int | None = None, date: str | None = None
) -> list[dict[str, Any]]:
    with Session(engine) as session:
        return _service(session).list_bookings(room_id=room_id, date=date)


def request_booking(
    lecturer_id: int,
    *,
    room_id: int,
    course_code: str,
    headcount: int,
    preferred_date: str,
    resources: str,
) -> dict[str, Any]:
    with Session(engine) as session:
        return _service(session).request_booking(
            lecturer_id,
            room_id=room_id,
            course_code=course_code,
            headcount=headcount,
            preferred_date=preferred_date,
            resources=resources,
        )


def coordinator_override_accept(coordinator_id: int, booking_id: int) -> dict[str, Any]:
    with Session(engine) as session:
        return _service(session).coordinator_override_accept(coordinator_id, booking_id)


def cancel_booking(actor_id: int, booking_id: int) -> dict[str, Any]:
    with Session(engine) as session:
        return _service(session).cancel_booking(actor_id, booking_id)


def get_confirmation(code: str) -> dict[str, Any]:
    with Session(engine) as session:
        return _service(session).get_confirmation(code)


def list_notifications(user_id: int) -> dict[str, Any]:
    with Session(engine) as session:
        return _service(session).list_notifications(user_id)


def list_conflicts(
    actor_id: int, *, room_id: int | None = None, date: str | None = None
) -> dict[str, Any]:
    with Session(engine) as session:
        return _service(session).list_conflicts(actor_id, room_id=room_id, date=date)


def get_conflict_policy() -> dict[str, Any]:
    with Session(engine) as session:
        return _service(session).get_conflict_policy()


def set_conflict_policy(actor_id: int, name: str) -> dict[str, Any]:
    with Session(engine) as session:
        return _service(session).set_conflict_policy(actor_id, name)


def create_room(actor_id: int, *, name: str, capacity: int | None = None) -> dict[str, Any]:
    with Session(engine) as session:
        return _service(session).create_room(actor_id, name=name, capacity=capacity)


def update_room_capacity(actor_id: int, room_id: int, capacity: int) -> dict[str, Any]:
    with Session(engine) as session:
        return _service(session).update_room_capacity(actor_id, room_id, capacity)
