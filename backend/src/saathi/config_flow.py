"""Widget config changes: proposal, approval by a second admin, canary release, promotion, rollback.

    propose (admin A)  ->  pending
    approve (admin B)  ->  canary (shown to canary_percent of visitors)   or live, if 100%
    reject             ->  rejected
    promote            ->  live (the old live version becomes 'previous')
    rollback           ->  a canary is withdrawn ('rolled_back'); otherwise live goes back to 'previous'

Visitors are split by a hash of their visitor id and the canary's version id, so each visitor keeps
seeing the same variant for the whole canary. With fewer than two admins configured nobody could
approve, so a proposal is approved by its author and the record says so.
"""

from __future__ import annotations

import hashlib
import json
import re
import time
from typing import Any

from pydantic import BaseModel, ConfigDict, Field, field_validator

from .db import DB

SOLO = "(no second admin configured)"


def readable_on_white(hex_color: str) -> bool:
    """WCAG contrast of white text on this colour is at least 4.5:1 (the widget puts white text on it)."""
    h = hex_color.lstrip("#")
    if len(h) == 3:
        h = "".join(c * 2 for c in h)
    rgb = [int(h[i:i + 2], 16) / 255 for i in (0, 2, 4)]
    lin = [c / 12.92 if c <= 0.03928 else ((c + 0.055) / 1.055) ** 2.4 for c in rgb]
    lum = 0.2126 * lin[0] + 0.7152 * lin[1] + 0.0722 * lin[2]
    return 1.05 / (lum + 0.05) >= 4.5


class WidgetConfig(BaseModel):
    """The settings an admin may change. Unknown keys are refused rather than stored silently."""
    model_config = ConfigDict(extra="forbid")

    brandColor: str | None = None
    accentColor: str | None = None
    title: str | None = Field(default=None, max_length=40)
    greeting: str | None = Field(default=None, max_length=400)

    @field_validator("brandColor", "accentColor")
    @classmethod
    def _colour(cls, v: str | None) -> str | None:
        if v is None:
            return v
        if not re.fullmatch(r"#([0-9a-fA-F]{3}|[0-9a-fA-F]{6})", v):
            raise ValueError("use a hex colour such as #0F5F66")
        if not readable_on_white(v):
            raise ValueError("too light: white text on it would be below 4.5:1 contrast")
        return v


class FlowError(Exception):
    def __init__(self, status: int, message: str):
        super().__init__(message)
        self.status = status


class ConfigFlow:
    def __init__(self, db: DB, admins: dict[str, str], require_approval: bool = True):
        self.db = db
        self.admins = admins
        self.require_approval = require_approval and len(admins) >= 2

    # ---------------------------------------------------------------- reads
    def _row(self, vid: int) -> dict[str, Any]:
        row = self.db.one("SELECT * FROM config_versions WHERE id=?", (vid,))
        if not row:
            raise FlowError(404, "no such config version")
        return row

    def versions(self, limit: int = 20) -> list[dict[str, Any]]:
        rows = self.db.all("SELECT * FROM config_versions ORDER BY id DESC LIMIT ?", (limit,))
        return [r | {"body": json.loads(r.pop("body_json") or "{}")} for r in rows]

    def for_visitor(self, visitor: str | None) -> tuple[int | None, dict[str, Any]]:
        """The config this visitor should see: the canary for its share of visitors, else live."""
        canary = self.db.one("SELECT id, body_json, canary_percent FROM config_versions WHERE status='canary' "
                             "ORDER BY id DESC LIMIT 1")
        if canary and visitor and self.bucket(canary["id"], visitor) < (canary["canary_percent"] or 0):
            row = canary
        else:
            row = self.db.one("SELECT id, body_json FROM config_versions WHERE status='live' ORDER BY id DESC LIMIT 1")
        if not row:
            return None, {}
        self.db.execute("UPDATE config_versions SET served = COALESCE(served, 0) + 1 WHERE id=?", (row["id"],))
        return row["id"], json.loads(row["body_json"] or "{}")

    @staticmethod
    def bucket(version_id: int, visitor: str) -> int:
        return int(hashlib.sha256(f"{version_id}:{visitor}".encode()).hexdigest()[:8], 16) % 100

    # ---------------------------------------------------------------- changes
    def propose(self, author: str, body: dict, note: str = "", canary_percent: int = 10) -> dict[str, Any]:
        cfg = WidgetConfig.model_validate(body).model_dump(exclude_none=True)
        if not 1 <= canary_percent <= 100:
            raise FlowError(422, "canary_percent must be 1-100")
        with self.db.tx() as c:
            c.execute("UPDATE config_versions SET status='superseded' WHERE status='pending'")
            vid = c.execute("INSERT INTO config_versions (created_at, author, status, body_json, note, canary_percent) "
                            "VALUES (?, ?, 'pending', ?, ?, ?)",
                            (time.time(), author, json.dumps(cfg), note, canary_percent)).lastrowid
        if not self.require_approval:
            return self._approve(vid, SOLO)
        return self._row(vid)

    def approve(self, vid: int, approver: str) -> dict[str, Any]:
        row = self._row(vid)
        if row["status"] != "pending":
            raise FlowError(409, f"version {vid} is {row['status']}, not pending")
        if self.require_approval and approver == row["author"]:
            raise FlowError(403, "a change must be approved by a different admin")
        return self._approve(vid, approver)

    def _approve(self, vid: int, approver: str) -> dict[str, Any]:
        row = self._row(vid)
        if row["canary_percent"] >= 100:
            return self._make_live(vid, approver)
        if self.db.one("SELECT id FROM config_versions WHERE status='canary'"):
            raise FlowError(409, "another canary is running: promote or roll it back first")
        self.db.execute("UPDATE config_versions SET status='canary', approved_by=?, approved_at=?, served=0 WHERE id=?",
                        (approver, time.time(), vid))
        return self._row(vid)

    def reject(self, vid: int, admin: str) -> dict[str, Any]:
        row = self._row(vid)
        if row["status"] != "pending":
            raise FlowError(409, f"version {vid} is {row['status']}, not pending")
        self.db.execute("UPDATE config_versions SET status='rejected', approved_by=?, approved_at=? WHERE id=?",
                        (admin, time.time(), vid))
        return self._row(vid)

    def promote(self, vid: int, admin: str) -> dict[str, Any]:
        if self._row(vid)["status"] != "canary":
            raise FlowError(409, f"version {vid} is not in canary")
        return self._make_live(vid, None, promoted_by=admin)

    def _make_live(self, vid: int, approver: str | None, promoted_by: str | None = None) -> dict[str, Any]:
        with self.db.tx() as c:
            c.execute("UPDATE config_versions SET status='previous' WHERE status='live'")
            c.execute("UPDATE config_versions SET status='live', approved_by=COALESCE(?, approved_by), "
                      "approved_at=COALESCE(approved_at, ?), promoted_by=?, promoted_at=? WHERE id=?",
                      (approver, time.time(), promoted_by, time.time(), vid))
        return self._row(vid)

    def rollback(self, admin: str) -> dict[str, Any]:
        canary = self.db.one("SELECT id FROM config_versions WHERE status='canary'")
        if canary:
            self.db.execute("UPDATE config_versions SET status='rolled_back', promoted_by=?, promoted_at=? WHERE id=?",
                            (admin, time.time(), canary["id"]))
            return {"rolled_back": canary["id"]}
        prev = self.db.one("SELECT id FROM config_versions WHERE status='previous' ORDER BY id DESC LIMIT 1")
        if not prev:
            raise FlowError(409, "no canary and no previous config version")
        with self.db.tx() as c:
            c.execute("UPDATE config_versions SET status='retired' WHERE status='live'")
            c.execute("UPDATE config_versions SET status='live' WHERE id=?", (prev["id"],))
        return {"live": prev["id"]}
