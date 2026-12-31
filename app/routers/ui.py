"""A small browser interface for the library booking API, served at /workshops.

It only calls the JSON API that already exists (/api/...), so it adds no new
business rules. The page is one self-contained document: no templates, no
static files and no extra dependencies.
"""

from fastapi import APIRouter
from fastapi.responses import HTMLResponse

router = APIRouter(tags=["ui"], include_in_schema=False)

PAGE = r"""<!doctype html>
<html lang="en">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>StackRoom - Workshop booking</title>
<style>
  :root { --ink:#13233a; --muted:#5b6b7f; --line:#d9e0e8; --bg:#eef1f4; --card:#fff; --accent:#c8962c; --ok:#1f7a4d; --bad:#b3372f; --warn:#9a6a00; }
  * { box-sizing: border-box; }
  [hidden] { display: none !important; }
  body { margin:0; font-family: system-ui, -apple-system, "Segoe UI", sans-serif; background:var(--bg); color:var(--ink); line-height:1.45; }
  header { background:#0d1b2e; color:#fff; padding:10px 20px; display:flex; align-items:center; gap:16px; flex-wrap:wrap; }
  header .brand { font-family: Georgia, serif; font-size:1.25rem; margin-right:auto; }
  header a { color:#cfd8e3; text-decoration:none; font-size:.9rem; }
  header .chip { background:#1d3050; border-radius:999px; padding:3px 12px; font-size:.85rem; }
  main { max-width:1000px; margin:0 auto; padding:20px; }
  section.card { background:var(--card); border:1px solid var(--line); border-radius:8px; padding:16px 18px; margin-bottom:16px; }
  h2 { margin:0 0 4px; font-size:1.1rem; border-left:4px solid var(--accent); padding-left:10px; }
  p.hint { color:var(--muted); font-size:.88rem; margin:4px 0 12px; }
  label { display:block; font-size:.85rem; color:var(--muted); margin-bottom:3px; }
  input, select { width:100%; padding:8px; border:1px solid var(--line); border-radius:6px; font-size:.95rem; background:#fff; }
  .grid { display:grid; grid-template-columns:repeat(auto-fit,minmax(170px,1fr)); gap:12px; margin-bottom:12px; }
  button { cursor:pointer; border:1px solid var(--ink); background:var(--ink); color:#fff; padding:8px 14px; border-radius:6px; font-size:.9rem; }
  button.secondary { background:#fff; color:var(--ink); }
  button.small { padding:4px 9px; font-size:.8rem; }
  button.danger { background:var(--bad); border-color:var(--bad); }
  table { width:100%; border-collapse:collapse; font-size:.88rem; }
  th, td { text-align:left; padding:7px 8px; border-bottom:1px solid var(--line); vertical-align:top; }
  th { color:var(--muted); font-weight:600; }
  .badge { display:inline-block; padding:1px 9px; border-radius:999px; font-size:.78rem; border:1px solid var(--line); }
  .s-accepted { color:var(--ok); border-color:var(--ok); }
  .s-rejected { color:var(--bad); border-color:var(--bad); }
  .s-cancelled { color:var(--muted); }
  .s-pending { color:var(--warn); border-color:var(--warn); }
  #message { margin-bottom:16px; }
  .msg { padding:10px 14px; border-radius:6px; border:1px solid var(--line); background:#fff; }
  .msg.good { border-color:var(--ok); background:#eaf6ef; }
  .msg.bad { border-color:var(--bad); background:#fbeceb; }
  .result { margin-top:12px; }
  .row { display:flex; gap:8px; flex-wrap:wrap; align-items:center; }
  .note { font-size:.84rem; color:var(--muted); }
  .free-low { color:var(--bad); font-weight:600; }
  .note-item { padding:8px 0; border-bottom:1px solid var(--line); }
  .note-item:last-child { border-bottom:none; }
</style>
</head>
<body>
<header>
  <span class="brand">StackRoom</span>
  <span class="chip" id="rule-chip" hidden></span>
  <a href="/docs" target="_blank" rel="noopener">API docs</a>
  <span class="chip" id="who" hidden></span>
  <button class="secondary small" id="signout" hidden>Sign out</button>
</header>
<main>
  <section class="card" id="login">
    <h2>Sign in</h2>
    <p class="hint">Use a library account, or pick a demo account below.</p>
    <form id="login-form">
      <div class="grid">
        <div><label for="email">Email</label><input id="email" type="email" autocomplete="username" required></div>
        <div><label for="password">Password</label><input id="password" type="password" autocomplete="current-password" required></div>
      </div>
      <div class="row"><button type="submit">Sign in</button><span class="note">Demo accounts:</span><span class="row" id="demo-buttons"></span></div>
    </form>
  </section>

  <div id="app" hidden>
    <div id="message" aria-live="polite"></div>

    <section class="card">
      <h2>Rooms and availability</h2>
      <p class="hint">Free places for the chosen date. Booked counts accepted and pending bookings only.</p>
      <div class="grid"><div><label for="view-date">Date</label><input id="view-date" type="date"></div></div>
      <div id="availability"></div>
    </section>

    <section class="card" id="book-section">
      <h2>Request a booking</h2>
      <p class="hint">If the room is full, your request is kept as rejected so a coordinator can review it.</p>
      <form id="book-form">
        <div class="grid">
          <div><label for="room">Room</label><select id="room"></select></div>
          <div><label for="date">Date</label><input id="date" type="date" required></div>
          <div><label for="headcount">Students</label><input id="headcount" type="number" min="1" value="10" required></div>
          <div><label for="course">Course code</label><input id="course" value="COMP2000" required></div>
          <div><label for="resources">Resources</label><input id="resources" value="projector" required></div>
        </div>
        <button type="submit">Submit request</button>
      </form>
      <div class="result" id="book-result"></div>
    </section>

    <section class="card">
      <h2 id="bookings-title">Bookings</h2>
      <div id="bookings"></div>
    </section>

    <section class="card" id="confirm-section">
      <h2>Check a confirmation</h2>
      <form id="confirm-form" class="row">
        <input id="confirm-code" placeholder="CONF-XXXXXXXX" style="max-width:260px" required>
        <button type="submit" class="secondary">Check</button>
      </form>
      <div class="result" id="confirm-result"></div>
    </section>

    <section class="card" id="notifications-section">
      <h2>My notifications</h2>
      <div id="notifications"></div>
    </section>

    <section class="card" id="review-section">
      <h2>Requests to review</h2>
      <p class="hint">Rejected requests. A coordinator can override only for a larger group, and capacity is never exceeded.</p>
      <div id="review"></div>
    </section>

    <section class="card" id="conflicts-section">
      <h2>Conflict decisions</h2>
      <p class="hint">Every conflict decision: the rule applied and whether an override was used.</p>
      <div id="conflicts"></div>
    </section>

    <section class="card" id="rule-section">
      <h2>Conflict rule</h2>
      <p class="hint">Choose how a full room is settled. The change applies to the next conflict.</p>
      <form id="rule-form" class="row">
        <select id="rule-select" style="max-width:260px"></select>
        <button type="submit">Apply rule</button>
      </form>
      <p class="note" id="rule-help"></p>
    </section>

    <section class="card" id="rooms-section">
      <h2>Manage rooms</h2>
      <form id="room-form" class="row">
        <input id="new-room-name" placeholder="New room name" style="max-width:220px" required>
        <input id="new-room-capacity" type="number" min="1" placeholder="Capacity" style="max-width:120px">
        <button type="submit">Add room</button>
      </form>
      <p class="hint">Leave capacity empty for the default of 30.</p>
      <div id="room-admin"></div>
    </section>
  </div>
</main>

<script>
(function () {
  "use strict";

  var DEFAULT_CAPACITY = 30;
  var DEFAULT_DATE = "2099-03-15";
  var ACTIVE = ["accepted", "pending"];
  var RULE_HELP = {
    earlier_wins: "Earlier bookings keep their places. A coordinator can still override for a larger group.",
    larger_cohort: "A larger group takes places only with an explicit coordinator override.",
    strict_earlier_wins: "Busy-period rule: earlier bookings always keep their places, even against a coordinator override."
  };
  var DEMO_USERS = [
    { label: "lecturer1", email: "lecturer1@example.com", password: "lect-dev" },
    { label: "lecturer2", email: "lecturer2@example.com", password: "lect-dev" },
    { label: "coordinator", email: "coord@example.com", password: "coord-dev" },
    { label: "admin", email: "admin@example.com", password: "admin-dev" }
  ];
  var SECTION_ROLES = {
    "book-section": ["lecturer"],
    "confirm-section": ["lecturer"],
    "notifications-section": ["lecturer"],
    "review-section": ["coordinator", "admin"],
    "conflicts-section": ["coordinator", "admin"],
    "rule-section": ["admin"],
    "rooms-section": ["admin"]
  };

  var state = { user: null, rooms: [], bookings: [], notifications: [], conflicts: [], policy: null };

  function $(id) { return document.getElementById(id); }

  function el(tag, text, className) {
    var node = document.createElement(tag);
    if (text !== undefined && text !== null) { node.textContent = String(text); }
    if (className) { node.className = className; }
    return node;
  }

  function clear(node) { node.textContent = ""; }

  function capacityOf(room) { return room.capacity === null || room.capacity === undefined ? DEFAULT_CAPACITY : Number(room.capacity); }

  function isStaff() { return !!state.user && (state.user.role === "coordinator" || state.user.role === "admin"); }

  function describeError(res) {
    var d = res && res.data && res.data.detail;
    if (typeof d === "string") { return d; }
    if (Array.isArray(d)) {
      return d.map(function (item) {
        return (item.loc ? item.loc.join(".") + ": " : "") + (item.msg || "");
      }).join("; ");
    }
    return "Request failed (HTTP " + (res ? res.status : "?") + ")";
  }

  function computeAvailability(rooms, bookings, date) {
    return rooms.map(function (room) {
      var capacity = capacityOf(room);
      var booked = bookings.filter(function (b) {
        return b.room_id === room.id && b.preferred_date === date && ACTIVE.indexOf(b.status) !== -1;
      }).reduce(function (sum, b) { return sum + Number(b.headcount); }, 0);
      return { room: room, capacity: capacity, booked: booked, free: Math.max(capacity - booked, 0) };
    });
  }

  function slotBooked(booking) {
    return state.bookings.filter(function (b) {
      return b.id !== booking.id && b.room_id === booking.room_id &&
        b.preferred_date === booking.preferred_date && ACTIVE.indexOf(b.status) !== -1;
    }).reduce(function (sum, b) { return sum + Number(b.headcount); }, 0);
  }

  function roomName(id) {
    for (var i = 0; i < state.rooms.length; i++) {
      if (state.rooms[i].id === id) { return state.rooms[i].name; }
    }
    return "Room " + id;
  }

  async function api(method, path, body) {
    var headers = {};
    if (body !== undefined) { headers["Content-Type"] = "application/json"; }
    if (state.user) { headers["X-User-Id"] = String(state.user.id); }
    var options = { method: method, headers: headers };
    if (body !== undefined) { options.body = JSON.stringify(body); }
    var response = await fetch("/api" + path, options);
    var data = null;
    try { data = await response.json(); } catch (e) { data = null; }
    return { ok: response.ok, status: response.status, data: data };
  }

  function notify(text, kind) {
    var box = $("message");
    clear(box);
    box.appendChild(el("div", text, "msg " + (kind || "")));
  }

  function badge(status) { return el("span", status, "badge s-" + status); }

  function button(label, handler, className) {
    var b = el("button", label, className || "secondary small");
    b.type = "button";
    b.addEventListener("click", handler);
    return b;
  }

  function makeTable(headers, rows, emptyText) {
    if (!rows.length) { return el("p", emptyText, "note"); }
    var table = el("table");
    var head = el("tr");
    headers.forEach(function (h) { head.appendChild(el("th", h)); });
    table.appendChild(head);
    rows.forEach(function (cells) {
      var tr = el("tr");
      cells.forEach(function (cell) {
        var td = el("td");
        if (cell !== null && typeof cell === "object") { td.appendChild(cell); } else { td.textContent = cell === null ? "" : String(cell); }
        tr.appendChild(td);
      });
      table.appendChild(tr);
    });
    return table;
  }

  function show(id, visible) { $(id).hidden = !visible; }

  function applyRoles() {
    var role = state.user ? state.user.role : null;
    Object.keys(SECTION_ROLES).forEach(function (id) {
      show(id, !!role && SECTION_ROLES[id].indexOf(role) !== -1);
    });
  }

  /* ---------- loading ---------- */

  async function loadAll() {
    var r = await api("GET", "/rooms");
    state.rooms = r.ok ? r.data.rooms : [];
    var b = await api("GET", "/bookings");
    state.bookings = b.ok ? b.data.bookings : [];
    var p = await api("GET", "/conflict-policy");
    state.policy = p.ok ? p.data : null;
    state.notifications = [];
    state.conflicts = [];
    if (state.user.role === "lecturer") {
      var n = await api("GET", "/notifications");
      state.notifications = n.ok ? n.data.notifications : [];
    }
    if (isStaff()) {
      var c = await api("GET", "/conflicts");
      state.conflicts = c.ok ? c.data.conflicts : [];
    }
    render();
  }

  /* ---------- rendering ---------- */

  function render() {
    applyRoles();
    renderRuleChip();
    renderAvailability();
    renderRoomSelect();
    renderBookings();
    renderNotifications();
    renderReview();
    renderConflicts();
    renderRule();
    renderRoomAdmin();
  }

  function renderRuleChip() {
    var chip = $("rule-chip");
    if (state.policy && state.policy.active) {
      chip.textContent = "Rule: " + state.policy.active;
      chip.hidden = false;
    } else {
      chip.hidden = true;
    }
  }

  function renderAvailability() {
    var date = $("view-date").value || DEFAULT_DATE;
    var rows = computeAvailability(state.rooms, state.bookings, date).map(function (a) {
      var free = el("span", a.free, a.free === 0 ? "free-low" : "");
      return [a.room.name, a.capacity + (a.room.capacity === null || a.room.capacity === undefined ? " (default)" : ""), a.booked, free];
    });
    var holder = $("availability");
    clear(holder);
    holder.appendChild(makeTable(["Room", "Capacity", "Booked", "Free"], rows, "No rooms yet."));
  }

  function renderRoomSelect() {
    var select = $("room");
    var previous = select.value;
    clear(select);
    state.rooms.forEach(function (room) {
      var option = el("option", room.name + " (" + capacityOf(room) + ")");
      option.value = String(room.id);
      select.appendChild(option);
    });
    if (previous) { select.value = previous; }
  }

  function bookingActions(b) {
    var box = el("span", null, "row");
    var mine = state.user.role === "lecturer" && b.lecturer_id === state.user.id;
    if (b.status === "accepted" && (mine || isStaff())) {
      box.appendChild(button("Cancel", function () { cancelBooking(b.id); }, "danger small"));
    }
    return box;
  }

  function renderBookings() {
    var staff = isStaff();
    $("bookings-title").textContent = staff ? "All bookings" : "My bookings";
    var list = staff ? state.bookings : state.bookings.filter(function (b) { return b.lecturer_id === state.user.id; });
    var rows = list.map(function (b) {
      return [
        "#" + b.id, roomName(b.room_id), b.preferred_date, b.course_code, b.headcount,
        badge(b.status), staff ? "Lecturer " + b.lecturer_id : (b.status === "accepted" ? (b.confirmation_code || "") : ""),
        bookingActions(b)
      ];
    });
    var holder = $("bookings");
    clear(holder);
    holder.appendChild(makeTable(
      ["ID", "Room", "Date", "Course", "Students", "Status", staff ? "Owner" : "Confirmation", ""],
      rows, "No bookings yet."
    ));
  }

  function renderNotifications() {
    var holder = $("notifications");
    clear(holder);
    if (!state.notifications.length) {
      holder.appendChild(el("p", "No notifications yet.", "note"));
      return;
    }
    state.notifications.slice().reverse().forEach(function (n) {
      var item = el("div", null, "note-item");
      item.appendChild(el("span", n.kind, "badge"));
      item.appendChild(el("div", n.message));
      holder.appendChild(item);
    });
  }

  function renderReview() {
    var holder = $("review");
    clear(holder);
    if (!isStaff()) { return; }
    var rows = state.bookings.filter(function (b) { return b.status === "rejected"; }).map(function (b) {
      var capacity = 0;
      state.rooms.forEach(function (room) { if (room.id === b.room_id) { capacity = capacityOf(room); } });
      return [
        "#" + b.id, roomName(b.room_id), b.preferred_date, b.course_code, b.headcount,
        slotBooked(b) + " of " + capacity + " booked",
        button("Override", function () { override(b.id); }, "small")
      ];
    });
    holder.appendChild(makeTable(
      ["ID", "Room", "Date", "Course", "Students", "Slot now", ""], rows, "No rejected requests."
    ));
  }

  function renderConflicts() {
    var holder = $("conflicts");
    clear(holder);
    if (!isStaff()) { return; }
    var rows = state.conflicts.slice().reverse().map(function (c) {
      return [
        "#" + c.id, roomName(c.room_id) + " " + c.preferred_date, "request #" + c.subject_booking_id,
        c.outcome, c.rule_applied, c.override_used ? "yes" : "no", c.displaced_ids || "none", c.reason
      ];
    });
    holder.appendChild(makeTable(
      ["ID", "Slot", "Subject", "Outcome", "Rule", "Override", "Displaced", "Reason"], rows, "No conflicts yet."
    ));
  }

  function renderRule() {
    if (!state.user || state.user.role !== "admin" || !state.policy) { return; }
    var select = $("rule-select");
    clear(select);
    (state.policy.available || []).forEach(function (name) {
      var option = el("option", name);
      option.value = name;
      select.appendChild(option);
    });
    select.value = state.policy.active;
    $("rule-help").textContent = RULE_HELP[state.policy.active] || "";
  }

  function renderRoomAdmin() {
    var holder = $("room-admin");
    clear(holder);
    if (!state.user || state.user.role !== "admin") { return; }
    var rows = state.rooms.map(function (room) {
      var input = el("input");
      input.type = "number";
      input.min = "1";
      input.value = String(capacityOf(room));
      input.style.maxWidth = "100px";
      return [room.name, input, button("Save capacity", function () { saveCapacity(room.id, input.value); }, "small")];
    });
    holder.appendChild(makeTable(["Room", "Capacity", ""], rows, "No rooms."));
  }

  /* ---------- actions ---------- */

  async function signIn(email, password) {
    var res = await api("POST", "/auth/login", { email: email, password: password });
    if (!res.ok) { notify("Sign in failed: " + describeError(res), "bad"); return; }
    state.user = res.data.user;
    try { sessionStorage.setItem("stackroom-user", JSON.stringify(state.user)); } catch (e) { /* storage off */ }
    $("who").textContent = (state.user.display_name || state.user.email) + " (" + state.user.role + ")";
    show("who", true);
    show("signout", true);
    show("login", false);
    show("app", true);
    clear($("message"));
    await loadAll();
  }

  function signOut() {
    state.user = null;
    try { sessionStorage.removeItem("stackroom-user"); } catch (e) { /* storage off */ }
    show("who", false);
    show("signout", false);
    show("rule-chip", false);
    show("app", false);
    show("login", true);
    clear($("book-result"));
    clear($("confirm-result"));
  }

  async function submitBooking(event) {
    event.preventDefault();
    var body = {
      room_id: Number($("room").value),
      course_code: $("course").value,
      headcount: Number($("headcount").value),
      preferred_date: $("date").value,
      resources: $("resources").value
    };
    var res = await api("POST", "/bookings", body);
    var holder = $("book-result");
    clear(holder);
    if (res.ok) {
      var booking = res.data.booking;
      holder.appendChild(el("div", "Booking confirmed. Confirmation code: " + booking.confirmation_code, "msg good"));
      if (res.data.displaced && res.data.displaced.length) {
        holder.appendChild(el("p", "Displaced booking(s): " + res.data.displaced.join(", "), "note"));
      }
    } else {
      var box = el("div", null, "msg bad");
      box.appendChild(el("div", "Not confirmed: " + describeError(res)));
      if (res.data && res.data.verdict) {
        box.appendChild(el("div", "Rule applied: " + res.data.verdict.rule, "note"));
      }
      if (res.data && res.data.booking_id) {
        box.appendChild(el("div", "Your request was saved as #" + res.data.booking_id + " so a coordinator can review it. See My notifications for alternatives.", "note"));
      }
      holder.appendChild(box);
    }
    await loadAll();
  }

  async function cancelBooking(id) {
    var res = await api("POST", "/bookings/" + id + "/cancel");
    notify(res.ok ? "Booking #" + id + " cancelled." : "Could not cancel: " + describeError(res), res.ok ? "good" : "bad");
    await loadAll();
  }

  async function override(id) {
    var res = await api("POST", "/bookings/" + id + "/override-accept");
    if (res.ok) {
      var displaced = res.data.displaced && res.data.displaced.length ? " Displaced: " + res.data.displaced.join(", ") + "." : "";
      notify("Override applied. Booking #" + id + " is now accepted." + displaced, "good");
    } else {
      notify("Override refused: " + describeError(res), "bad");
    }
    await loadAll();
  }

  async function checkConfirmation(event) {
    event.preventDefault();
    var code = $("confirm-code").value.trim();
    var res = await api("GET", "/confirmations/" + encodeURIComponent(code));
    var holder = $("confirm-result");
    clear(holder);
    if (res.ok) {
      var b = res.data.booking;
      holder.appendChild(el("div", "Valid: " + roomName(b.room_id) + " on " + b.preferred_date + ", " + b.headcount + " students, " + b.course_code + ".", "msg good"));
    } else {
      holder.appendChild(el("div", "Not valid: " + describeError(res), "msg bad"));
    }
  }

  async function applyRule(event) {
    event.preventDefault();
    var res = await api("PUT", "/conflict-policy", { policy: $("rule-select").value });
    notify(res.ok ? "Conflict rule is now " + res.data.active + "." : "Could not change the rule: " + describeError(res), res.ok ? "good" : "bad");
    await loadAll();
  }

  async function addRoom(event) {
    event.preventDefault();
    var raw = $("new-room-capacity").value;
    var res = await api("POST", "/rooms", { name: $("new-room-name").value, capacity: raw === "" ? null : Number(raw) });
    notify(res.ok ? "Room added." : "Could not add the room: " + describeError(res), res.ok ? "good" : "bad");
    if (res.ok) { $("new-room-name").value = ""; $("new-room-capacity").value = ""; }
    await loadAll();
  }

  async function saveCapacity(roomId, value) {
    var res = await api("PUT", "/rooms/" + roomId, { capacity: Number(value) });
    notify(res.ok ? "Capacity updated. It applies to the next booking." : "Could not update: " + describeError(res), res.ok ? "good" : "bad");
    await loadAll();
  }

  /* ---------- start ---------- */

  function init() {
    $("view-date").value = DEFAULT_DATE;
    $("date").value = DEFAULT_DATE;
    $("view-date").addEventListener("change", renderAvailability);
    $("login-form").addEventListener("submit", function (event) {
      event.preventDefault();
      signIn($("email").value, $("password").value);
    });
    DEMO_USERS.forEach(function (demo) {
      $("demo-buttons").appendChild(button(demo.label, function () { signIn(demo.email, demo.password); }));
    });
    $("signout").addEventListener("click", signOut);
    $("book-form").addEventListener("submit", submitBooking);
    $("confirm-form").addEventListener("submit", checkConfirmation);
    $("rule-form").addEventListener("submit", applyRule);
    $("room-form").addEventListener("submit", addRoom);
    try {
      var saved = sessionStorage.getItem("stackroom-user");
      if (saved) {
        state.user = JSON.parse(saved);
        $("who").textContent = (state.user.display_name || state.user.email) + " (" + state.user.role + ")";
        show("who", true);
        show("signout", true);
        show("login", false);
        show("app", true);
        loadAll();
      }
    } catch (e) { /* ignore a bad saved session */ }
  }

  init();
})();
</script>
</body>
</html>
"""


@router.get("/", response_class=HTMLResponse)
@router.get("/workshops", response_class=HTMLResponse)
def app_page() -> str:
    """The booking interface."""
    return PAGE
