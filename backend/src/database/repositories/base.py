from __future__ import annotations

from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from ..connection import Database


class BaseRepository:
    """Shared base class giving every repository access to the Database."""

    def __init__(self, db: "Database") -> None:
        self._db = db
