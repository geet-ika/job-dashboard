from sqlalchemy import inspect, text
from sqlalchemy.ext.asyncio import create_async_engine, async_sessionmaker, AsyncSession
from sqlalchemy.orm import DeclarativeBase

from app.config import settings

engine = create_async_engine(settings.database_url, echo=False)
SessionLocal = async_sessionmaker(engine, expire_on_commit=False)

class Base(DeclarativeBase):
    pass

async def get_session() -> AsyncSession:
    async with SessionLocal() as session:
        yield session

async def sync_missing_columns(bind=None) -> None:
    """
    Dev-only schema healer for SQLite, run at startup after create_all.

    create_all only creates tables that don't exist yet - it never alters an
    existing table, so a jobs.db from before a model gained a new column would
    otherwise 500 on first query. SQLite's ALTER TABLE only supports adding
    columns (no rename/drop/constraint changes), so this only ever adds
    columns/indexes that are missing - it never touches existing data.
    """
    bind = bind or engine
    async with bind.begin() as conn:
        await conn.run_sync(_sync_missing_columns_sync)

def _sync_missing_columns_sync(sync_conn) -> None:
    inspector = inspect(sync_conn)
    existing_tables = set(inspector.get_table_names())

    for table in Base.metadata.tables.values():
        if table.name not in existing_tables:
            continue  # brand new table - already created by create_all

        existing_columns = {col["name"] for col in inspector.get_columns(table.name)}
        for column in table.columns:
            if column.name in existing_columns:
                continue
            col_type = column.type.compile(dialect=sync_conn.dialect)
            sync_conn.execute(
                text(f'ALTER TABLE "{table.name}" ADD COLUMN "{column.name}" {col_type}')
            )

        existing_indexes = {idx["name"] for idx in inspector.get_indexes(table.name)}
        for index in table.indexes:
            if index.name not in existing_indexes:
                index.create(bind=sync_conn, checkfirst=True)
