"""Booking use cases (request, override, cancel, confirm).

``BookingService`` is the context of the Strategy pattern: it runs the
``CapacityGuard``, asks the active ``ConflictResolutionStrategy`` to settle any
conflict, applies the decision, records it, and notifies the lecturers affected.

It depends only on small repository-like objects, so it has no database or web
imports and can be unit-tested with in-memory fakes. ``app/services/bookings.py``
wires it to the real SQL repositories.
"""

from __future__ import annotations

import threading
from datetime import date as _date, timedelta
from datetime import datetime, timezone
from typing import Any, Callable
from uuid import uuid4

from app.models import room
from app.services.conflicts import (
    CapacityGuard,
    ConflictPolicy,
    Resolution,
    decide,
)
from app.services.notifications import NotificationService

STAFF_ROLES = {"coordinator", "admin"}


def _now() -> str:
    return datetime.now(timezone.utc).replace(microsecond=0).isoformat()


def _ok(**data: Any) -> dict[str, Any]:
    return {"ok": True, **data}


def _err(message: str, *, code: str = "bad_request", **extra: Any) -> dict[str, Any]:
    return {"ok": False, "error": message, "code": code, **extra}


def _new_code() -> str:
    return f"CONF-{uuid4().hex[:8].upper()}"


def validate_request(
    *, course_code: Any, headcount: Any, preferred_date: Any, resources: Any
) -> dict[str, str]:
    """Return a message per invalid field. An empty dict means the request is valid."""
    errors: dict[str, str] = {}
    if not str(course_code or "").strip():
        errors["course_code"] = "course code is required"
    if not str(resources or "").strip():
        errors["resources"] = "resources are required"
    try:
        count = int(headcount)
    except (TypeError, ValueError):
        errors["headcount"] = "headcount must be a whole number"
    else:
        if count <= 0:
            errors["headcount"] = "headcount must be positive"
    text = str(preferred_date or "")
    try:
        if len(text) != 10:
            raise ValueError
        _date.fromisoformat(text)
    except ValueError:
        errors["preferred_date"] = "date must be in the form YYYY-MM-DD"
    return errors


class BookingService:
    def __init__(
        self,
        *,
        bookings: Any,
        rooms: Any,
        records: Any,
        notifications: NotificationService,
        policy: ConflictPolicy,
        get_user: Callable[[int], dict[str, Any] | None],
        commit: Callable[[], None],
        lock: Any = None,
        now: Callable[[], str] = _now,
        guard: CapacityGuard | None = None,
    ) -> None:
        self.bookings = bookings
        self.rooms = rooms
        self.records = records
        self.notifications = notifications
        self.policy = policy
        self._get_user = get_user
        self._commit = commit
        self._lock = lock or threading.Lock()
        self._now = now
        self.guard = guard or CapacityGuard()

    # ---- reads ------------------------------------------------------------

    def list_rooms(self) -> list[dict[str, Any]]:
        return self.rooms.list()

    def list_bookings(
        self, *, room_id: int | None = None, date: str | None = None
    ) -> list[dict[str, Any]]:
        return self.bookings.list(room_id=room_id, date=date)

    def get_confirmation(self, code: str) -> dict[str, Any]:
        row = self.bookings.get_by_confirmation_code(code)
        if row is None:
            return _err("not found", code="not_found")
        if row["status"] != "accepted":
            return _err(
                f"confirmation is no longer valid (booking is {row['status']})",
                code="not_found",
            )
        return _ok(booking=row)

    def list_notifications(self, user_id: int) -> dict[str, Any]:
        if not self._get_user(user_id):
            return _err("unknown user", code="unauthorized")
        return _ok(notifications=self.notifications.list_for_user(user_id))

    def list_conflicts(
        self, actor_id: int, *, room_id: int | None = None, date: str | None = None
    ) -> dict[str, Any]:
        user = self._get_user(actor_id)
        if not user or user["role"] not in STAFF_ROLES:
            return _err("coordinator/admin only", code="forbidden")
        return _ok(conflicts=self.records.list(room_id=room_id, date=date))

    # ---- conflict policy ----------------------------------------------------

    def get_conflict_policy(self) -> dict[str, Any]:
        return _ok(
            active=self.policy.get_active_name(), available=self.policy.available()
        )

    def set_conflict_policy(self, actor_id: int, name: str) -> dict[str, Any]:
        user = self._get_user(actor_id)
        if not user or user["role"] != "admin":
            return _err("admin only", code="forbidden")
        try:
            self.policy.set_active(name)
        except ValueError as exc:
            return _err(str(exc))
        self._commit()
        return self.get_conflict_policy()

    # ---- room administration (R6) ---------------------------------------------

    def create_room(
        self, actor_id: int, *, name: str, capacity: int | None = None
    ) -> dict[str, Any]:
        user = self._get_user(actor_id)
        if not user or user["role"] != "admin":
            return _err("admin only", code="forbidden")
        name = (name or "").strip()
        if not name:
            return _err("room name is required")
        if capacity is not None and int(capacity) <= 0:
            return _err("capacity must be positive")
        with self._lock:
            if any(r["name"].lower() == name.lower() for r in self.rooms.list()):
                return _err("a room with that name already exists")
            room = self.rooms.add({"name": name, "capacity": capacity})
            self._commit()
            return _ok(room=room)

    def update_room_capacity(
        self, actor_id: int, room_id: int, capacity: int
    ) -> dict[str, Any]:
        """Change a room's capacity. It applies to the next booking check."""
        user = self._get_user(actor_id)
        if not user or user["role"] != "admin":
            return _err("admin only", code="forbidden")
        try:
            capacity = int(capacity)
        except (TypeError, ValueError):
            return _err("capacity must be a whole number")
        if capacity <= 0:
            return _err("capacity must be positive")
        with self._lock:
            if self.rooms.get(room_id, lock=True) is None:
                return _err("room not found", code="not_found")
            room = self.rooms.update(room_id, capacity=capacity)
            self._commit()
            return _ok(room=room)

    # ---- requesting a booking -----------------------------------------------

    def request_booking(
        self,
        lecturer_id: int,
        *,
        room_id: int,
        course_code: str,
        headcount: int,
        preferred_date: str,
        resources: str,
    ) -> dict[str, Any]:
        user = self._get_user(lecturer_id)
        if not user or user["role"] != "lecturer":
            return _err("lecturers only", code="forbidden")

        errors = validate_request(
            course_code=course_code,
            headcount=headcount,
            preferred_date=preferred_date,
            resources=resources,
        )
        if errors:
            return _err(
                "invalid request: " + "; ".join(f"{k}: {v}" for k, v in errors.items()),
                errors=errors,
            )

        with self._lock:
            room = self.rooms.get(room_id, lock=True)
            if room is None:
                return _err("room not found", code="not_found")

            existing = self.bookings.list_for_slot(room_id, preferred_date)
            created_at = self._now()
            incoming = {
                "lecturer_id": lecturer_id,
                "room_id": room_id,
                "course_code": course_code.strip(),
                "headcount": int(headcount),
                "preferred_date": preferred_date,
                "resources": resources.strip(),
                "created_at": created_at,
            }
            resolution = decide(
                incoming=incoming,
                existing=existing,
                room=room,
                strategy=self.policy.get_active(),
                guard=self.guard,
            )

            if not resolution.accepted:
                return self._reject_request(
                    incoming, existing, room, resolution, lecturer_id
                )

            booking = self.bookings.add(
                {
                    **incoming,
                    "status": "accepted",
                    "override_used": 1 if resolution.override_used else 0,
                    "confirmation_code": _new_code(),
                }
            )
            self._release(resolution.displace_ids, room, resolution)
            if resolution.conflict:
                self._record(
                    booking, existing, "accepted", resolution, decided_by=lecturer_id
                )
            self.notifications.send(
                lecturer_id,
                booking["id"],
                "confirmed",
                self.notifications.confirmed_message(booking, room["name"]),
                created_at,
            )
            self._commit()
            return _ok(
                booking=booking,
                verdict=resolution.to_dict(),
                displaced=list(resolution.displace_ids),
            )

    def _reject_request(
        self,
        incoming: dict[str, Any],
        existing: list[dict[str, Any]],
        room: dict[str, Any],
        resolution: Resolution,
        lecturer_id: int,
    ) -> dict[str, Any]:
        """Turn down a request. Real conflicts are kept so a coordinator can review them."""
        if not resolution.conflict:
            return _err(resolution.reason, verdict=resolution.to_dict())

        rejected = self.bookings.add(
            {**incoming, "status": "rejected", "override_used": 0, "confirmation_code": None}
        )
        self._record(rejected, existing, "rejected", resolution, decided_by=lecturer_id)
        self.notifications.send(
            lecturer_id,
            rejected["id"],
            "rejected",
            self.notifications.rejected_message(
                rejected,
                room["name"],
                resolution.reason,
                self.guard.capacity(room),
                self.guard.occupied(existing),
                self._alternatives(room["id"], incoming["preferred_date"], incoming["headcount"]),
                self._alternative_dates(room, incoming["preferred_date"], incoming["headcount"]),
            ),
            incoming["created_at"],
        )
        self._commit()
        return _err(
            resolution.reason,
            verdict=resolution.to_dict(),
            booking_id=rejected["id"],
        )

    # ---- coordinator override -----------------------------------------------

    def coordinator_override_accept(
        self, coordinator_id: int, booking_id: int
    ) -> dict[str, Any]:
        """Let a coordinator explicitly override for a larger cohort.

        Only a rejected request can be overridden. Capacity is never exceeded.
        """
        user = self._get_user(coordinator_id)
        if not user or user["role"] not in STAFF_ROLES:
            return _err("coordinator/admin only", code="forbidden")

        with self._lock:
            booking = self.bookings.get(booking_id)
            if booking is None:
                return _err("booking not found", code="not_found")
            if booking["status"] == "accepted":
                return _err("booking is already accepted")
            if booking["status"] == "cancelled":
                return _err("cancelled bookings cannot be reinstated")

            room = self.rooms.get(booking["room_id"], lock=True)
            if room is None:
                return _err("room not found", code="not_found")
            existing = self.bookings.list_for_slot(
                booking["room_id"], booking["preferred_date"], exclude_id=booking_id
            )
            resolution = decide(
                incoming=booking,
                existing=existing,
                room=room,
                strategy=self.policy.get_active(),
                guard=self.guard,
                override_requested=True,
            )

            if not resolution.accepted:
                if resolution.conflict:
                    self._record(
                        booking, existing, "rejected", resolution, decided_by=coordinator_id
                    )
                    self._commit()
                return _err(resolution.reason, verdict=resolution.to_dict())

            updated = self.bookings.update(
                booking_id,
                status="accepted",
                override_used=1 if resolution.override_used else 0,
                confirmation_code=booking.get("confirmation_code") or _new_code(),
            )
            self._release(resolution.displace_ids, room, resolution)
            if resolution.conflict:
                self._record(
                    updated, existing, "accepted", resolution, decided_by=coordinator_id
                )
            self.notifications.send(
                updated["lecturer_id"],
                booking_id,
                "approved",
                self.notifications.confirmed_message(updated, room["name"]),
                self._now(),
            )
            self._commit()
            return _ok(
                booking=updated,
                verdict=resolution.to_dict(),
                displaced=list(resolution.displace_ids),
            )

    # ---- cancelling ---------------------------------------------------------

    def cancel_booking(self, actor_id: int, booking_id: int, reason: str | None = None) -> dict[str, Any]:
        user = self._get_user(actor_id)
        if not user:
            return _err("unknown user", code="unauthorized")

        with self._lock:
            booking = self.bookings.get(booking_id)
            if booking is None:
                return _err("booking not found", code="not_found")
            role = user["role"]
            if role == "lecturer" and booking["lecturer_id"] != actor_id:
                return _err("forbidden", code="forbidden")
            if role not in {"lecturer", "coordinator", "admin"}:
                return _err("forbidden", code="forbidden")
            if booking["status"] == "cancelled":
                return _err("booking is already cancelled")

            updated = self.bookings.update(booking_id, status="cancelled")
            if booking["lecturer_id"] != actor_id:
                room = self.rooms.get(booking["room_id"])
                self.notifications.send(
                    booking["lecturer_id"],
                    booking_id,
                    "cancelled",
                self.notifications.cancelled_message(
                    booking,
                    room["name"] if room else "the room",
                    role,
                    reason,
                self._alternatives(
                    booking["room_id"],
                    booking["preferred_date"],
                    booking["headcount"],
                ),
                ),
                    self._now(),
                )
            self._commit()
            return _ok(booking=updated)

    # ---- helpers ------------------------------------------------------------

    def _release(
        self, booking_ids: tuple[int, ...], room: dict[str, Any], resolution: Resolution
    ) -> None:
        """Take places away from displaced bookings and tell their lecturers."""
        for booking_id in booking_ids:
            victim = self.bookings.update(booking_id, status="rejected")
            if victim:
                self.notifications.send(
                    victim["lecturer_id"],
                    booking_id,
                    "displaced",
                    self.notifications.displaced_message(
                        victim, room["name"], resolution.reason
                    ),
                    self._now(),
                )

    def _record(
        self,
        booking: dict[str, Any],
        existing: list[dict[str, Any]],
        outcome: str,
        resolution: Resolution,
        *,
        decided_by: int,
    ) -> dict[str, Any]:
        """Keep an audit entry of the rule applied and whether an override occurred."""
        return self.records.add(
            {
                "room_id": booking["room_id"],
                "preferred_date": booking["preferred_date"],
                "subject_booking_id": booking["id"],
                "outcome": outcome,
                "rule_applied": resolution.rule,
                "override_used": 1 if resolution.override_used else 0,
                "competing_ids": ",".join(
                    str(b["id"]) for b in self.guard.active(existing)
                ),
                "displaced_ids": ",".join(str(i) for i in resolution.displace_ids),
                "reason": resolution.reason,
                "decided_by": decided_by,
                "created_at": self._now(),
            }
        )

    def _alternatives(self, room_id: int, date: str, headcount: int) -> list[str]:
        """Other rooms that could take this request on the same date."""
        names: list[str] = []
        for other in self.rooms.list():
            if other["id"] == room_id:
                continue
            booked = self.bookings.list_for_slot(other["id"], date)
            if self.guard.fits({"headcount": headcount}, booked, other):
                names.append(other["name"])
        return names

    def _alternative_dates(
        self, room: dict[str, Any], date: str, headcount: int
    ) -> list[str]:
        """Find dates within the next seven days when this room can fit the request."""
        alternatives: list[str] = []
        requested_date = _date.fromisoformat(date)

        for days in range(1, 8):
            candidate = (requested_date + timedelta(days=days)).isoformat()
            booked = self.bookings.list_for_slot(room["id"], candidate)

            if self.guard.fits({"headcount": headcount}, booked, room):
                alternatives.append(candidate)

        return alternatives