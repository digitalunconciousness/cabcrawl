# Copyright Greybard Diagnostic and Design. AGPL-3.0 with an attribution term: see NOTICE.
"""Maintenance and work-log models."""

from __future__ import annotations

import json
from datetime import datetime, timezone

from app.extensions import db


class MaintenanceRecord(db.Model):
    """A maintenance / repair work order."""

    __tablename__ = "maintenance_record"

    id: int = db.Column(db.Integer, primary_key=True)
    game_id: int | None = db.Column(
        db.Integer, db.ForeignKey("game.id"), nullable=True
    )
    work_order_type: str = db.Column(db.String(50), default="game")
    location_description: str | None = db.Column(db.String(200), nullable=True)
    issue_description: str = db.Column(db.Text, nullable=False)
    fix_description: str | None = db.Column(db.Text, nullable=True)
    work_notes: str | None = db.Column(db.Text, nullable=True)
    parts_used: str | None = db.Column(db.Text, nullable=True)
    cost: float | None = db.Column(db.Float, nullable=True)
    date_reported: datetime = db.Column(
        db.DateTime, default=lambda: datetime.now(timezone.utc)
    )
    date_fixed: datetime | None = db.Column(db.DateTime, nullable=True)
    status: str = db.Column(db.String(20), default="Open")
    priority: str = db.Column(db.String(20), default="Medium")
    # Whether this fault takes the machine out of play (feature step 2). Staff must choose
    # when they raise an order for a machine; None means it was never stated (older orders,
    # coin-door reports, GATBOX, general orders), and such an order never changes status.
    # app/services/downtime.py keeps Game.status in step with the open "down" orders.
    machine_down: bool | None = db.Column(db.Boolean, nullable=True)
    technician: str | None = db.Column(db.String(50), nullable=True)
    photos: str | None = db.Column(db.Text, nullable=True)
    # Who reported it and who fixed it (usability round). Someone signed in is a user; someone
    # at a coin door has no account and types a name, which is free text and unverified.
    reported_by: str | None = db.Column(db.String(60), nullable=True)
    reported_by_id: int | None = db.Column(
        db.Integer, db.ForeignKey("user.id", ondelete="SET NULL",
                                  name="fk_maintenance_record_reported_by_id"),
        nullable=True, index=True)
    fixed_by_id: int | None = db.Column(
        db.Integer, db.ForeignKey("user.id", ondelete="SET NULL",
                                  name="fk_maintenance_record_fixed_by_id"),
        nullable=True, index=True)
    # The preventive maintenance task that raised it (feature step 5, app/services/upkeep.py).
    pm_task_id: int | None = db.Column(
        db.Integer, db.ForeignKey("maintenance_task.id", ondelete="SET NULL",
                                  name="fk_maintenance_record_pm_task_id"),
        nullable=True, index=True)

    # Where this order came from, and how not to create it twice.
    #
    # external_id is the id the originating system gave it -- for GATBOX, the uid from
    # contract/v1. Unique, so the same order pushed twice is recognised rather than
    # duplicated, and nullable because an order raised here in the app has no external id.
    external_id: str | None = db.Column(db.String(64), unique=True, nullable=True)
    source: str = db.Column(db.String(20), default="web")
    # The metered session that prompted it, when there was one.
    rail_session_id: int | None = db.Column(
        db.Integer, db.ForeignKey("rail_session.id"), nullable=True
    )

    # Relationships
    #
    # The traces attached to this order after it was raised. Separate from rail_session_id,
    # which is the one that prompted it -- see RailSessionTag for why they are kept apart.
    session_tags = db.relationship(
        "RailSessionTag",
        backref="order",
        lazy=True,
        cascade="all, delete-orphan",
        order_by="RailSessionTag.created",
    )
    pm_task = db.relationship("MaintenanceTask")
    reported_by_user = db.relationship("User", foreign_keys=[reported_by_id])
    fixed_by_user = db.relationship("User", foreign_keys=[fixed_by_id])
    work_logs = db.relationship(
        "WorkLog",
        backref="maintenance_record",
        lazy=True,
        cascade="all, delete-orphan",
        order_by="WorkLog.timestamp",
    )

    @property
    def reporter(self) -> str | None:
        """Who reported it, in words, or None for an older order that never said."""
        if self.reported_by_user is not None:
            return self.reported_by_user.username
        if self.source == "coindoor":
            return f"{self.reported_by}, at the coin door" if self.reported_by else "The coin door"
        return {"gatbox": "GATBOX", "pm": "Preventive maintenance"}.get(self.source)

    @property
    def fixer(self) -> str | None:
        """Who fixed it: the person who closed it, else the technician named on it."""
        if self.fixed_by_user is not None:
            return self.fixed_by_user.username
        return self.technician or None

    # ------------------------------------------------------------------
    # Photo helpers (stored as JSON list in the ``photos`` column)
    # ------------------------------------------------------------------
    def get_photos(self) -> list[str]:
        """Return the list of photo filenames."""
        if self.photos:
            try:
                return json.loads(self.photos)
            except (json.JSONDecodeError, TypeError):
                return []
        return []

    def add_photo(self, filename: str) -> None:
        """Append *filename* to the photo list (no duplicates)."""
        photos = self.get_photos()
        if filename not in photos:
            photos.append(filename)
            self.photos = json.dumps(photos)

    def remove_photo(self, filename: str) -> None:
        """Remove *filename* from the photo list."""
        photos = self.get_photos()
        if filename in photos:
            photos.remove(filename)
            self.photos = json.dumps(photos) if photos else None

    def __repr__(self) -> str:
        return f"<MaintenanceRecord id={self.id} status={self.status!r}>"


class WorkLog(db.Model):
    """A time-stamped log entry on a maintenance record."""

    __tablename__ = "work_log"

    id: int = db.Column(db.Integer, primary_key=True)
    maintenance_id: int = db.Column(
        db.Integer, db.ForeignKey("maintenance_record.id"), nullable=False
    )
    user_id: int = db.Column(
        db.Integer, db.ForeignKey("user.id"), nullable=False
    )
    work_description: str = db.Column(db.Text, nullable=False)
    parts_used: str | None = db.Column(db.Text, nullable=True)
    time_spent: float | None = db.Column(db.Float, nullable=True)
    cost_incurred: float | None = db.Column(db.Float, nullable=True)
    timestamp: datetime = db.Column(
        db.DateTime, default=lambda: datetime.now(timezone.utc)
    )

    user = db.relationship("User", backref="work_logs")

    def __repr__(self) -> str:
        return f"<WorkLog id={self.id} maintenance_id={self.maintenance_id}>"
