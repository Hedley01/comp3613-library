# Class Diagram: As Built in Sprint 2

The Sprint 1 design (docs/sprint1/class-diagram.md) is implemented with the changes listed under the diagram.

```mermaid
classDiagram
    direction LR

    class LibraryRouter {
        <<module>>
    }
    class bookings {
        <<module>>
        +request_booking(lecturer_id, room_id, course_code, headcount, preferred_date, resources)
        +coordinator_override_accept(coordinator_id, booking_id)
        +cancel_booking(actor_id, booking_id)
    }
    class BookingService {
        +request_booking(lecturer_id, room_id, course_code, headcount, preferred_date, resources)
        +coordinator_override_accept(coordinator_id, booking_id)
        +cancel_booking(actor_id, booking_id, reason)
        +get_confirmation(code)
        +set_conflict_policy(actor_id, name)
        +create_room(actor_id, name, capacity)
        +update_room_capacity(actor_id, room_id, capacity)
    }
    class CapacityGuard {
        +occupied(existing)
        +exceeds_room(incoming, room)
        +fits(incoming, existing, room)
    }
    class ConflictPolicy {
        +available()
        +get_active()
        +set_active(name)
    }
    class ConflictResolutionStrategy {
        <<interface>>
        +resolve(incoming, existing, room, override_requested) Resolution
    }
    class EarlierRequestWins
    class LargerCohortOverride
    class StrictEarlierWins
    class Resolution {
        +decision
        +rule
        +reason
        +override_used
        +displace_ids
        +conflict
    }
    class NotificationService {
        +send(user_id, booking_id, kind, message, created_at)
    }
    class BookingRepository
    class RoomRepository
    class ConflictRecordRepository
    class NotificationRepository
    class PolicySettingRepository
    class Booking
    class Room
    class ConflictRecord
    class Notification
    class PolicySetting

    LibraryRouter --> bookings : calls
    bookings --> BookingService : builds with the SQL repositories
    BookingService --> CapacityGuard : checks capacity first
    BookingService --> ConflictPolicy : asks for the active strategy
    BookingService --> NotificationService : tells the lecturers
    BookingService --> BookingRepository : loads and saves bookings
    BookingService --> RoomRepository : loads and changes rooms
    BookingService --> ConflictRecordRepository : records each decision
    ConflictPolicy o-- ConflictResolutionStrategy : active strategy
    ConflictPolicy --> PolicySettingRepository : stores the choice
    ConflictResolutionStrategy <|.. EarlierRequestWins
    ConflictResolutionStrategy <|.. LargerCohortOverride
    ConflictResolutionStrategy <|.. StrictEarlierWins
    EarlierRequestWins ..> LargerCohortOverride : explicit override
    ConflictResolutionStrategy ..> Resolution : returns
    NotificationService --> NotificationRepository : stores messages
    BookingRepository ..> Booking
    RoomRepository ..> Room
    ConflictRecordRepository ..> ConflictRecord
    NotificationRepository ..> Notification
    PolicySettingRepository ..> PolicySetting
```

## Changes from the Sprint 1 design

| Sprint 1 | As built |
|---|---|
| `CoursePriority` (optional) | Not built, because INT-1 does not define the ranking. A new strategy class is all it needs |
| `LargerCohortOverride` only on explicit coordinator override | Same. Both selectable rules refuse a larger cohort without an override |
| `BookingRepository`, `RoomRepository` | Same, plus `ConflictRecordRepository`, `NotificationRepository` and `PolicySettingRepository` |
| `Resolution` returned by strategies | Same, with a `conflict` flag so only real conflicts are recorded |
| `BookingService` as the context | Same. `bookings.py` is a thin wiring module that builds it with the SQL repositories |
| `Booking` gains fields to store the Resolution | `Booking` is unchanged. The Resolution is stored in a separate `ConflictRecord` table |
| Two selectable rules | Three: `StrictEarlierWins` was added so the policy switch changes outcomes |
