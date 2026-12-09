# Sprint 2: Pattern Evidence (Strategy for same-slot conflict resolution)

## Summary

The inherited `resolve_slot_request()` mixed capacity, earlier-wins and larger-cohort rules in one nested function and got several of them wrong. Sprint 2 replaces it with the **Strategy** pattern designed in Sprint 1. The booking code now asks "who wins?" through one interface, the active rule is a stored setting the administrator can switch, and every decision is recorded and notified.

## Where the pattern lives

| Participant | File |
|---|---|
| `ConflictResolutionStrategy` (interface), `Resolution` | `app/services/conflicts.py` |
| `EarlierRequestWins` (default), `LargerCohortOverride`, `StrictEarlierWins` | `app/services/conflicts.py` |
| `CapacityGuard`, `decide()` | `app/services/conflicts.py` |
| `ConflictPolicy` (active strategy) and `PolicySettingRepository` | `app/services/conflicts.py`, `app/repositories/conflict.py` |
| `BookingService` (context) | `app/services/booking_service.py` |
| `BookingRepository`, `RoomRepository`, `ConflictRecordRepository`, `NotificationRepository` | `app/repositories/` |
| `NotificationService` | `app/services/notifications.py` |
| Wiring (routes to services to repositories to models) | `app/routers/library.py`, `app/services/bookings.py` |
| Tests | `tests/test_conflicts_unit.py`, `tests/test_booking_service.py`, `tests/test_notifications_unit.py`, `tests/test_library_api.py` |

## How a request is decided

1. `BookingService.request_booking` validates the request and takes a lock on the booking flow.
2. `CapacityGuard` checks that the request fits the room, then whether it fits beside the bookings already on the slot. If it fits, it is accepted and no strategy is consulted.
3. Only when the slot cannot hold everyone does the **active strategy** decide. `EarlierRequestWins` rejects the later request. `LargerCohortOverride` also rejects it unless a coordinator has explicitly overridden. With an override, it displaces strictly smaller bookings, as few as possible, protecting earlier bookings among equal sizes.
4. A coordinator can explicitly override a rejected request. `EarlierRequestWins` hands an override to `LargerCohortOverride`, so it only succeeds for a larger cohort and never exceeds capacity.
5. The decision is stored as a `ConflictRecord` (rule, override flag, displaced bookings), and the lecturers affected receive a notification with the reason.

## Demonstration in the running system

Reset with `python manage.py init`, start with `python manage.py run`, and use `/docs`. Seeded users: coordinator 1, admin 2, lecturer1 3, lecturer2 4 (check with `python manage.py users`). Workshop A holds 30 and already has a booking of 20 students on 2099-03-15.

**A. Default rule, then a coordinator override**

1. `POST /api/bookings` as user 4: room 1, `COMP2000`, headcount 25, date `2099-03-15`, resources `projector`. Result: 400, "slot is full: 20 of 30 places are already booked by earlier requests". The response carries a `booking_id` (the rejected request) and `verdict.rule` = `earlier_wins`.
2. `POST /api/bookings/{booking_id}/override-accept` as user 1. Result: 200, the booking is accepted with `override_used` 1, and booking 1 is displaced.
3. `GET /api/conflicts` as user 1 shows both decisions. `GET /api/notifications` as user 3 shows the "released" message with the reason. `GET /api/confirmations/CONF-SEED01` now returns 404.

**B. Switching the active rule (reset first)**

1. As user 4, make the same request as step A1. Result: 400, "slot is full". Note the `booking_id`.
2. `PUT /api/conflict-policy` as user 2 with `{"policy": "strict_earlier_wins"}`. Result: 200, `active` is `strict_earlier_wins`.
3. `POST /api/bookings/{booking_id}/override-accept` as user 1. Result: 400, "override refused: the strict earlier-wins rule is active. slot is full: 20 of 30 places are already booked by earlier requests". `GET /api/bookings` shows booking 1 still accepted and nobody displaced.
4. `PUT /api/conflict-policy` as user 2 with `{"policy": "earlier_wins"}`. Result: 200.
5. Repeat the override from step 3. Result: 200, the booking is accepted with `override_used` 1 and booking 1 is displaced. The same override gives a different outcome under a different rule.

## Starter defects fixed

| Starter behaviour (reproduced in Sprint 1) | Fix | Test |
|---|---|---|
| 25 booked plus 10 requested was accepted in a 30 seat room | Capacity counts the total already booked | `test_earlier_wins_rejects_overbooking`, `test_overbooking_is_rejected` |
| A later request of equal size was accepted ("coexist") | `EarlierRequestWins` | `test_earlier_wins_keeps_an_equal_sized_earlier_booking` |
| A larger cohort displaced a booking with no override | A larger cohort only wins by an explicit coordinator override | `test_larger_cohort_does_not_win_without_an_explicit_override`, `test_larger_request_does_not_displace_without_an_override` |
| Cancelled bookings still blocked or were displaced | Only accepted and pending bookings count | `test_cancelled_booking_never_blocks_the_slot` |
| The latest booking was treated as the winner | Displacement protects earlier bookings among equal sizes | `test_larger_cohort_protects_the_earlier_booking_among_equal_sizes` |
| Overrides could stretch capacity by 5 | Capacity is never exceeded | `test_no_soft_capacity_stretch_for_overrides` |
| The rule applied and displaced bookings were not stored | `ConflictRecord` | `test_conflict_decisions_are_recorded_for_staff` |
| Displaced and cancelled bookings kept a working confirmation | The lookup only returns accepted bookings | `test_coordinator_override_displaces_the_smaller_cohort`, `test_cancelled_booking_stops_working_as_a_confirmation_and_frees_the_slot` |
| Override-accept ignored a reject verdict | Override respects the decision | `test_override_is_refused_when_the_request_is_not_larger` |
| Incomplete requests were accepted | `validate_request` | `test_incomplete_request_gets_clear_feedback` |
| The losing lecturer was never told | `NotificationService` | `test_losing_lecturer_is_told_the_outcome_and_the_reason` |
| Simultaneous requests could both be accepted | A lock around the booking flow, plus a row lock on Postgres | the simultaneous-request test in `tests/test_booking_service.py` |
| The administrator could not manage rooms | `POST /api/rooms`, `PUT /api/rooms/{id}` | `test_admin_changes_a_room_capacity_and_it_applies_to_the_next_booking` |

## Changes from the Sprint 1 design

- `CoursePriority` was not built. INT-1 never defined how courses are ranked, so it stays a future extension that needs only a new strategy class.
- `LargerCohortOverride` is used only for an explicit coordinator override, as in Sprint 1. Both selectable rules refuse a larger cohort without one.
- Added `ConflictRecordRepository`, `NotificationRepository` and `PolicySettingRepository`, and three tables (`ConflictRecord`, `Notification`, `PolicySetting`). The `Booking` table is unchanged.
- Rejected conflicts are saved as `rejected` bookings so a coordinator can review and override them.
- - Added `StrictEarlierWins`, a busy-period rule that refuses even explicit coordinator overrides (INT-1), so switching the policy changes outcomes (R4, R9).

## Known gaps

- Actions are identified by the `X-User-Id` header, so a caller can claim another role (NFR3). Roles are enforced for every action, but identities are not verified.
- There is no pending state. Requests are decided at once and a coordinator can override a rejected one, so R12 (approve or deny each request) is only partly met.
- The starter stores a date only, so there is no time slot (A9).
- The service accepts a cancellation reason, but `POST /api/bookings/{id}/cancel` has no way to send one, so R15 is only partly met (alternative rooms are still included).
- R16 is partly met: a rejection gives the room capacity, the places already booked, and alternative rooms and dates, but no alternative times and not the size of each competing request.
- Not built: a dedicated availability view (R13, though `GET /api/rooms` and `GET /api/bookings` return the data), review-before-send (R17), calendar, reminders, messaging and history views (R19 to R22), and the `CoursePriority` rule.
- The row lock only takes effect on Postgres. Concurrency is tested at service level with threads, not against Postgres.

## Test results

<img width="1203" height="920" alt="image" src="https://github.com/user-attachments/assets/9c0ad022-4339-42fa-982b-225eb1c3e95d" />
