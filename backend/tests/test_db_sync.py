import pytest
from sqlalchemy import text
from sqlalchemy.ext.asyncio import create_async_engine

from app.services.db import Base, sync_missing_columns


@pytest.mark.asyncio
async def test_sync_missing_columns_adds_missing_column_and_preserves_data():
    """A DB created before job_id existed should gain the column without losing rows"""
    engine = create_async_engine("sqlite+aiosqlite:///:memory:")

    async with engine.begin() as conn:
        # Simulate a pre-migration jobs table missing the job_id column
        await conn.execute(text("""
            CREATE TABLE jobs (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                company TEXT NOT NULL,
                title TEXT NOT NULL,
                status VARCHAR NOT NULL DEFAULT 'sourced'
            )
        """))
        await conn.execute(text("INSERT INTO jobs (company, title) VALUES ('OldCo', 'Old Title')"))

    await sync_missing_columns(engine)

    async with engine.begin() as conn:
        result = await conn.execute(text("PRAGMA table_info(jobs)"))
        columns = {row[1] for row in result.fetchall()}
        assert "job_id" in columns

        result = await conn.execute(text("SELECT company, title, job_id FROM jobs"))
        rows = result.fetchall()
        assert rows == [("OldCo", "Old Title", None)]

    await engine.dispose()


@pytest.mark.asyncio
async def test_sync_missing_columns_is_idempotent():
    """Running sync twice on an already-current schema should not error"""
    engine = create_async_engine("sqlite+aiosqlite:///:memory:")

    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)

    await sync_missing_columns(engine)
    await sync_missing_columns(engine)  # second run should be a no-op, not an error

    await engine.dispose()
