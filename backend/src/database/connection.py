from __future__ import annotations

import asyncio
from contextlib import asynccontextmanager
from pathlib import Path
from typing import AsyncIterator

import aiosqlite
import structlog

log = structlog.get_logger(__name__)

_MIGRATIONS_DIR = Path(__file__).parent / "migrations"


class Database:
    """Thin async wrapper around a single aiosqlite connection.

    Lifecycle:
        db = Database(path)
        await db.connect()        # opens connection, runs migrations
        ...                       # application runs
        await db.disconnect()     # closes connection cleanly

    Thread safety: aiosqlite serialises writes; concurrent reads are fine
    because we enable WAL mode. The _write_lock prevents concurrent
    transactions from interleaving.
    """

    def __init__(self, db_path: Path) -> None:
        self._path = db_path
        self._conn: aiosqlite.Connection | None = None
        self._write_lock = asyncio.Lock()

    # ── Lifecycle ─────────────────────────────────────────────────────────────

    async def connect(self) -> None:
        self._path.parent.mkdir(parents=True, exist_ok=True)
        self._conn = await aiosqlite.connect(self._path)
        self._conn.row_factory = aiosqlite.Row
        await self._configure()
        await self._run_migrations()
        log.info("database_connected", path=str(self._path))

    async def disconnect(self) -> None:
        if self._conn is not None:
            await self._conn.close()
            self._conn = None
            log.info("database_disconnected")

    # ── Internal setup ────────────────────────────────────────────────────────

    async def _configure(self) -> None:
        assert self._conn
        # WAL for concurrent reads + single writer; FK enforcement.
        await self._conn.executescript(
            "PRAGMA journal_mode=WAL;"
            "PRAGMA foreign_keys=ON;"
            "PRAGMA synchronous=NORMAL;"
            "PRAGMA temp_store=MEMORY;"
            "PRAGMA cache_size=-32000;"  # ~32 MB page cache
        )
        await self._conn.commit()

    async def _run_migrations(self) -> None:
        assert self._conn
        await self._conn.execute(
            """
            CREATE TABLE IF NOT EXISTS schema_migrations (
                version    TEXT PRIMARY KEY,
                applied_at TEXT NOT NULL DEFAULT (datetime('now'))
            )
            """
        )
        await self._conn.commit()

        migration_files = sorted(_MIGRATIONS_DIR.glob("*.sql"))
        for migration_path in migration_files:
            version = migration_path.stem
            row = await (
                await self._conn.execute(
                    "SELECT 1 FROM schema_migrations WHERE version = ?", (version,)
                )
            ).fetchone()
            if row is not None:
                continue

            log.info("applying_migration", version=version)
            sql = migration_path.read_text(encoding="utf-8")
            await self._conn.executescript(sql)
            await self._conn.execute(
                "INSERT INTO schema_migrations (version) VALUES (?)", (version,)
            )
            await self._conn.commit()
            log.info("migration_applied", version=version)

    # ── Query helpers ─────────────────────────────────────────────────────────

    @property
    def conn(self) -> aiosqlite.Connection:
        if self._conn is None:
            raise RuntimeError("Database.connect() has not been called yet.")
        return self._conn

    @asynccontextmanager
    async def transaction(self) -> AsyncIterator[aiosqlite.Connection]:
        """Async context manager for serialised write transactions.

        Commits on clean exit; rolls back on any exception.
        """
        async with self._write_lock:
            try:
                yield self.conn
                await self.conn.commit()
            except Exception:
                await self.conn.rollback()
                raise

    async def fetchone(
        self, sql: str, params: tuple = ()
    ) -> aiosqlite.Row | None:
        cursor = await self.conn.execute(sql, params)
        return await cursor.fetchone()

    async def fetchall(
        self, sql: str, params: tuple = ()
    ) -> list[aiosqlite.Row]:
        cursor = await self.conn.execute(sql, params)
        return await cursor.fetchall()

    async def execute(self, sql: str, params: tuple = ()) -> aiosqlite.Cursor:
        return await self.conn.execute(sql, params)
