# Copyright Greybard Diagnostic and Design. AGPL-3.0 with an attribution term: see NOTICE.
"""What each role can *see* on each page: the links and form actions it is offered.

The route matrix pins what a role may do. This pins what each page offers it, which is a
different thing today (FEATURES.md F-31): templates gate buttons with their own
``has_role`` checks, and several disagree with the routes they link to.

The expected values live in ``snapshots/visibility.json``, captured from the pre-redesign
templates. A new template must offer every role the same actions, or the snapshot is
regenerated on purpose and the diff of that JSON file is reviewed like code:

    UPDATE_SNAPSHOTS=1 python -m pytest tests/characterization/test_visibility.py

Only same-site paths count, recorded as ``endpoint(arg=seeded name)``; query strings are
dropped; ``/static`` and the retired ``/skeeball`` are ignored.
"""
from __future__ import annotations

import json
import os
import re
from pathlib import Path

import pytest

from char_support import LEVEL, login
from test_routes_get import PAGES

SNAPSHOT = Path(__file__).parent / "snapshots" / "visibility.json"
ATTR = re.compile(r'\b(?:href|action|formaction)\s*=\s*"(/[^"#?]*)')
UPDATING = os.environ.get("UPDATE_SNAPSHOTS") == "1"

# The HTML pages a signed-in role can open (downloads have no links to offer).
HTML_PAGES = [p for p in PAGES if p[5] == "text/html"]
ROLES = [r for r in LEVEL if r != "anon"]


# Which seeded table a URL argument points into, and that table's seeded ids by name.
ARG_TABLE = {"game_id": "game", "item_id": "item", "record_id": "order", "task_id": "task",
             "channel_id": "channel", "device_id": "device",
             "maintenance_id": "order", "request_id": "request", "alert_id": "alert",
             "place_id": "place", "category_id": "category", "supplier_id": "supplier",
             "link_id": "supplier_link", "order_id": "purchase_order", "line_id": "order_line",
             "unit_id": "unit", "count_id": "stock_count", "res_id": "reservation"}
# delete_play_record's record_id is a play record, not a work order.
ENDPOINT_ARG_TABLE = {("games.delete_play_record", "record_id"): "play"}


def _names(floor: dict) -> dict:
    return {
        "game": {floor["raider"]: "raider", floor["pinball"]: "pinball",
                 floor["courier"]: "courier"},
        "item": {floor["belt"]: "belt", floor["fuse"]: "fuse", floor["cpu"]: "cpu"},
        "order": {floor["open_order"]: "open_order", floor["closed_order"]: "closed_order",
                  floor["general"]: "general"},
        "request": {floor["request"]: "request"},
        "alert": {floor["alert"]: "alert"},
        "task": {floor["task"]: "task"},
        "channel": {floor["channel"]: "channel"},
        "device": {floor["device"]: "device"},
        "place": {floor["back_room"]: "back_room", floor["shelf"]: "shelf"},
        "category": {floor["category"]: "category"},
        "supplier": {floor["supplier"]: "supplier"},
        "supplier_link": {floor["supplier_link"]: "supplier_link"},
        "purchase_order": {floor["order"]: "purchase_order"},
        "order_line": {floor["order_line"]: "order_line"},
        "unit": {floor["unit"]: "unit", floor["unit_in_game"]: "unit_in_game"},
        "stock_count": {floor["stock_count"]: "stock_count"},
        "reservation": {floor["reservation"]: "reservation"},
        "play": {},
    }


def offered(app, html: str, floor: dict) -> list[str]:
    """Each same-site link or form target as ``endpoint(arg=name)``.

    Resolved through the URL map so an id is labelled by the argument it fills, never by
    guessing from the path. A path the map does not know is kept verbatim: a dead link is
    exactly the kind of thing this snapshot should show.
    """
    names = _names(floor)
    adapter = app.url_map.bind("localhost")
    found = set()
    for path in ATTR.findall(html):
        if path.startswith(("/static", "/skeeball")):  # skeeball was retired 2026-10-08
            continue
        try:
            endpoint, args = adapter.match(path, method="GET")
        except Exception:  # noqa: BLE001 -- a POST-only route, or a dead link
            try:
                endpoint, args = adapter.match(path, method="POST")
            except Exception:  # noqa: BLE001
                found.add(f"UNROUTED {path}")
                continue
        parts = []
        for key, value in sorted(args.items()):
            table = ENDPOINT_ARG_TABLE.get((endpoint, key)) or ARG_TABLE.get(key)
            if table == "play":
                value = "play"
            elif table:
                value = names[table].get(value, "?")
            parts.append(f"{key}={value}")
        found.add(f"{endpoint}({', '.join(parts)})")
    return sorted(found)


def _capture(client, floor) -> dict:
    out: dict = {}
    for rule, build, minimum, *_ in HTML_PAGES:
        for role in ROLES:
            if LEVEL[role] < LEVEL[minimum]:
                continue
            client.post("/logout")
            login(client, role)
            resp = client.get(build(floor))
            assert resp.status_code == 200, (rule, role)
            out.setdefault(rule, {})[role] = offered(client.application, resp.get_data(as_text=True), floor)
    return out


@pytest.fixture()
def snapshot(client, floor):
    current = _capture(client, floor)
    if UPDATING:
        SNAPSHOT.parent.mkdir(exist_ok=True)
        SNAPSHOT.write_text(json.dumps(current, indent=1, sort_keys=True) + "\n")
    return current


def test_snapshot_exists():
    assert SNAPSHOT.exists(), "run once with UPDATE_SNAPSHOTS=1 to capture the baseline"


def test_each_role_is_offered_the_same_actions(snapshot):
    expected = json.loads(SNAPSHOT.read_text())
    assert set(snapshot) == set(expected), "pages added or removed"
    for rule in expected:
        for role in expected[rule]:
            assert snapshot[rule].get(role) == expected[rule][role], f"{rule} as {role}"


REACHABLE = Path(__file__).parent / "snapshots" / "reachable.json"


def test_no_page_becomes_unreachable(snapshot):
    """Every endpoint a role could reach by following links before must stay reachable.

    The new nav keeps sections only (their sub-pages are linked from the section pages), so a
    redesigned page may drop a link only if another page still offers it. The pinned list can
    grow freely; shrinking it is a deliberate, reviewed edit of snapshots/reachable.json.
    """
    pinned = json.loads(REACHABLE.read_text())
    minimum = _minimum_roles()
    for role, endpoints in pinned.items():
        now = {x.split("(")[0] for page in snapshot.values() for x in page.get(role, [])}
        # A link the role would be refused at is not a page it can reach; dropping it is a fix.
        allowed = {e for e in endpoints if LEVEL[role] >= LEVEL[minimum.get(e, "readonly")]}
        lost = sorted(allowed - now)
        assert lost == [], f"{role} can no longer reach: {lost}"


def _minimum_roles() -> dict[str, str]:
    """Endpoint -> minimum role, from the GET matrix and the POST list."""
    from flask import current_app

    from test_routes_post import POSTS

    floor = {k: 1 for k in ("raider", "pinball", "courier", "belt", "fuse", "alert",
                            "open_order", "closed_order", "general", "request", "task", "channel",
                            "device", "back_room", "shelf", "category", "supplier",
                            "supplier_link", "order", "order_line", "cpu", "unit",
                            "unit_in_game", "stock_count", "reservation")}
    floor["session_uid"] = "d" * 32
    adapter = current_app.url_map.bind("localhost")
    out = {}
    for _rule, build, minimum, *_ in PAGES:
        out[adapter.match(build(floor).split("?")[0], method="GET")[0]] = minimum
    for build, minimum in POSTS:
        out[adapter.match(build(floor), method="POST")[0]] = minimum
    return out
