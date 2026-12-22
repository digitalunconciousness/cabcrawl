# Copyright Greybard Diagnostic and Design. AGPL-3.0 with an attribution term: see NOTICE.
"""The machine page: everything one cabinet's page shows, gathered in one place."""
from __future__ import annotations

import re
from dataclasses import dataclass, field
from datetime import date

from app.models import Game, MaintenanceRecord, PlayRecord, RailSession
from app.services.history import timeline

OPEN_STATUSES = ("Open", "In_Progress")
RECENT_PLAYS = 10
RECENT_MOVES = 12
RECENT_CLOSED = 10


@dataclass
class MachinePage:
    game: Game
    open_orders: list[MaintenanceRecord]
    closed_orders: list[MaintenanceRecord]
    closed_total: int
    recent_plays: list[PlayRecord]
    can_add_baseline: bool
    rail_last: RailSession | None
    rail_count: int
    daily_revenue: float | None
    daily_plays: float | None
    manual_url: str
    moves: list = field(default_factory=list)      # GameEvent, newest first
    # The last order closed as Fixed: how it was fixed last time, and by whom (usability round).
    last_fixed: MaintenanceRecord | None = None
    # Inventory step 6: parts used on it over all its orders, per part: (item, quantity,
    # cost), most spent first; and their total.
    parts_used: list = field(default_factory=list)
    parts_cost: float = 0.0
    extra: dict = field(default_factory=dict)

    @property
    def can_record_plays(self) -> bool:
        return self.game.counter_status == "Working"


def klov_url(name: str) -> str:
    """The machine's page in the Killer List of Videogames, where its manuals live.

    The same slug rules the old template applied inline: lower case, spaces and dots to
    hyphens, '&' to 'and', and ! ( ) : ' dropped.
    """
    slug = name.lower().replace("&", "and")
    slug = re.sub(r"[ .]", "-", slug)
    slug = re.sub(r"[!():']", "", slug)
    return f"https://www.arcade-museum.com/Videogame/{slug}#manuals"


def machine_page(game: Game, today: date | None = None) -> MachinePage:
    orders = (
        MaintenanceRecord.query.filter_by(game_id=game.id)
        .order_by(MaintenanceRecord.date_reported.desc(), MaintenanceRecord.id.desc())
        .all()
    )
    open_orders = [o for o in orders if o.status in OPEN_STATUSES]
    closed = [o for o in orders if o.status not in OPEN_STATUSES]

    recent_plays = (
        PlayRecord.query.filter_by(game_id=game.id)
        .order_by(PlayRecord.date_recorded.desc(), PlayRecord.id.desc())
        .limit(RECENT_PLAYS)
        .all()
    )
    any_plays = recent_plays or PlayRecord.query.filter_by(game_id=game.id).first()

    rail_last = (
        RailSession.query.filter_by(game_id=game.id)
        .order_by(RailSession.started.desc().nullslast(), RailSession.id.desc())
        .first()
    )
    rail_count = RailSession.query.filter_by(game_id=game.id).count()

    daily = daily_plays = None
    if game.date_added:
        days = ((today or date.today()) - game.date_added.date()).days or 1
        daily = (game.total_revenue or 0.0) / days
        daily_plays = (game.total_plays or 0) / days

    return MachinePage(
        game=game,
        open_orders=open_orders,
        closed_orders=closed[:RECENT_CLOSED],
        closed_total=len(closed),
        recent_plays=recent_plays,
        can_add_baseline=not any_plays,
        rail_last=rail_last,
        rail_count=rail_count,
        daily_revenue=daily,
        daily_plays=daily_plays,
        manual_url=klov_url(game.name),
        moves=timeline(game.id, limit=RECENT_MOVES),
        last_fixed=max((o for o in closed if o.status == "Fixed"),
                       key=lambda o: (o.date_fixed or o.date_reported, o.id), default=None),
        **_parts_used([o.id for o in orders]),
    )


def _parts_used(order_ids: list[int]) -> dict:
    """What its work orders took out of stock, summed per part, at the price paid then."""
    from app.models import MaintenanceInventoryUsage

    totals: dict[int, list] = {}
    if order_ids:
        for use in MaintenanceInventoryUsage.query.filter(
                MaintenanceInventoryUsage.maintenance_id.in_(order_ids)):
            row = totals.setdefault(use.item_id, [use.item, 0, 0.0])
            row[1] += use.quantity_used or 0
            row[2] += use.total_cost or 0.0
    rows = sorted((tuple(r) for r in totals.values()), key=lambda r: (-r[2], r[0].name))
    return {"parts_used": rows, "parts_cost": sum(r[2] for r in rows)}


@dataclass
class MachineList:
    games: list[Game]
    open_order_ids: set[int]
    locations: list[str]
    statuses: list[str]
    floor_count: int
    warehouse_count: int


def list_machines(search: str = "", location: str = "", status: str = "") -> MachineList:
    """The machine list, filtered. Search is case-insensitive on every database (``contains``
    was case-sensitive on PostgreSQL), over the name and the manufacturer."""
    from app.extensions import db

    query = Game.query
    if search:
        like = f"%{search}%"
        query = query.filter(Game.name.ilike(like) | Game.manufacturer.ilike(like))
    if location:
        query = query.filter_by(location=location)
    if status:
        query = query.filter_by(status=status)
    games = query.order_by(Game.name.asc()).all()

    open_ids = {
        gid for (gid,) in db.session.query(MaintenanceRecord.game_id)
        .filter(MaintenanceRecord.status.in_(OPEN_STATUSES), MaintenanceRecord.game_id.isnot(None))
        .distinct()
    }
    counts = dict(db.session.query(Game.location, db.func.count(Game.id)).group_by(Game.location).all())
    return MachineList(
        games=games,
        open_order_ids=open_ids,
        locations=sorted(loc for (loc,) in db.session.query(Game.location.distinct()) if loc),
        statuses=sorted(st for (st,) in db.session.query(Game.status.distinct()) if st),
        floor_count=counts.get("Floor", 0),
        warehouse_count=counts.get("Warehouse", 0),
    )
