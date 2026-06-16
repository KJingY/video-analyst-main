"""Shared pytest fixtures for the video-analyst backend test suite."""

from __future__ import annotations

import asyncio
from pathlib import Path

import pytest
import pytest_asyncio

# Ensure backend root is on sys.path even when running pytest from repo root.
import sys
sys.path.insert(0, str(Path(__file__).parent.parent))

from src.database.connection import Database
from src.database.repositories import (
    MessageRepository,
    ReportRepository,
    SessionRepository,
    VideoRepository,
)


# ── Event loop ────────────────────────────────────────────────────────────────

@pytest.fixture(scope="session")
def event_loop_policy():
    return asyncio.DefaultEventLoopPolicy()


# ── In-memory database ────────────────────────────────────────────────────────

@pytest_asyncio.fixture
async def db(tmp_path: Path) -> Database:
    """Fresh SQLite database in a temp directory per test."""
    database = Database(tmp_path / "test.db")
    await database.connect()
    yield database
    await database.disconnect()


# ── Repositories ──────────────────────────────────────────────────────────────

@pytest_asyncio.fixture
async def session_repo(db: Database) -> SessionRepository:
    return SessionRepository(db)


@pytest_asyncio.fixture
async def message_repo(db: Database) -> MessageRepository:
    return MessageRepository(db)


@pytest_asyncio.fixture
async def video_repo(db: Database) -> VideoRepository:
    return VideoRepository(db)


@pytest_asyncio.fixture
async def report_repo(db: Database) -> ReportRepository:
    return ReportRepository(db)
