"""Library workshop booking scenario JSON API (OpenAPI /docs)."""

from __future__ import annotations

from typing import Any

from fastapi import APIRouter, Header, HTTPException
from fastapi.responses import JSONResponse
from pydantic import BaseModel, Field

from app.services import bookings
from app.services import library_auth as auth

router = APIRouter(tags=["library"])


class LoginBody(BaseModel):
    email: str
    password: str


class BookingBody(BaseModel):
    room_id: int
    course_code: str = ""
    headcount: int
    preferred_date: str = Field(description="ISO date YYYY-MM-DD")
    resources: str = ""


class RoomBody(BaseModel):
    name: str
    capacity: int | None = Field(default=None, description="Places; empty means the default of 30")


class CapacityBody(BaseModel):
    capacity: int


class PolicyBody(BaseModel):
    policy: str = Field(description="Name of the conflict policy, e.g. earlier_wins")


def _actor_id(x_user_id: str | None) -> int:
    if not x_user_id:
        raise HTTPException(status_code=401, detail="X-User-Id header required")
    try:
        return int(x_user_id)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail="X-User-Id must be int") from exc


def _fail(result: dict[str, Any]) -> HTTPException:
    """Error for the new endpoints: 403 for role problems, 400 otherwise."""
    status = 403 if result.get("code") == "forbidden" else 400
    return HTTPException(status_code=status, detail=result.get("error"))


@router.post("/auth/login")
def login(body: LoginBody) -> dict[str, Any]:
    user = auth.login(body.email, body.password)
    if not user:
        raise HTTPException(status_code=401, detail="invalid credentials")
    return {"user": user}


@router.get("/rooms")
def rooms() -> dict[str, Any]:
    return {"rooms": bookings.list_rooms()}


@router.post("/rooms")
def create_room(
    body: RoomBody, x_user_id: str | None = Header(default=None)
) -> dict[str, Any]:
    """Add a workshop room. Admins only."""
    result = bookings.create_room(
        _actor_id(x_user_id), name=body.name, capacity=body.capacity
    )
    if not result.get("ok"):
        raise _fail(result)
    return result


@router.put("/rooms/{room_id}")
def update_room(
    room_id: int, body: CapacityBody, x_user_id: str | None = Header(default=None)
) -> dict[str, Any]:
    """Change a room's capacity; it applies to the next booking check. Admins only."""
    result = bookings.update_room_capacity(_actor_id(x_user_id), room_id, body.capacity)
    if not result.get("ok"):
        raise _fail(result)
    return result


@router.get("/bookings")
def list_all(room_id: int | None = None, date: str | None = None) -> dict[str, Any]:
    return {"bookings": bookings.list_bookings(room_id=room_id, date=date)}


@router.post("/bookings")
def create_booking(
    body: BookingBody, x_user_id: str | None = Header(default=None)
) -> Any:
    result = bookings.request_booking(
        _actor_id(x_user_id),
        room_id=body.room_id,
        course_code=body.course_code,
        headcount=body.headcount,
        preferred_date=body.preferred_date,
        resources=body.resources,
    )
    if not result.get("ok"):
        content: dict[str, Any] = {"detail": result.get("error")}
        # A turned-down conflict is kept as a rejected booking so a coordinator can
        # review it; tell the caller which one, plus the rule that decided it.
        for key in ("booking_id", "verdict", "errors"):
            if key in result:
                content[key] = result[key]
        return JSONResponse(status_code=400, content=content)
    return result


@router.post("/bookings/{booking_id}/override-accept")
def override_accept(
    booking_id: int, x_user_id: str | None = Header(default=None)
) -> dict[str, Any]:
    result = bookings.coordinator_override_accept(_actor_id(x_user_id), booking_id)
    if not result.get("ok"):
        raise HTTPException(status_code=400, detail=result.get("error"))
    return result


@router.post("/bookings/{booking_id}/cancel")
def cancel(
    booking_id: int, x_user_id: str | None = Header(default=None)
) -> dict[str, Any]:
    result = bookings.cancel_booking(_actor_id(x_user_id), booking_id)
    if not result.get("ok"):
        raise HTTPException(status_code=400, detail=result.get("error"))
    return result


@router.get("/confirmations/{code}")
def confirmation(code: str) -> dict[str, Any]:
    result = bookings.get_confirmation(code)
    if not result.get("ok"):
        raise HTTPException(status_code=404, detail=result.get("error"))
    return result


@router.get("/notifications")
def notifications(x_user_id: str | None = Header(default=None)) -> dict[str, Any]:
    """The caller's own in-system notifications."""
    result = bookings.list_notifications(_actor_id(x_user_id))
    if not result.get("ok"):
        raise _fail(result)
    return result


@router.get("/conflicts")
def conflicts(
    room_id: int | None = None,
    date: str | None = None,
    x_user_id: str | None = Header(default=None),
) -> dict[str, Any]:
    """Audit of conflict decisions. Coordinators and admins only."""
    result = bookings.list_conflicts(_actor_id(x_user_id), room_id=room_id, date=date)
    if not result.get("ok"):
        raise _fail(result)
    return result


@router.get("/conflict-policy")
def get_conflict_policy() -> dict[str, Any]:
    return bookings.get_conflict_policy()


@router.put("/conflict-policy")
def set_conflict_policy(
    body: PolicyBody, x_user_id: str | None = Header(default=None)
) -> dict[str, Any]:
    """Switch the active conflict rule. Admins only."""
    result = bookings.set_conflict_policy(_actor_id(x_user_id), body.policy)
    if not result.get("ok"):
        raise _fail(result)
    return result
