from collections.abc import Iterator
from contextlib import asynccontextmanager, contextmanager
from datetime import timedelta
from math import ceil
from typing import Annotated, Literal
from uuid import UUID

from fastapi import Depends, HTTPException, Request
from psycopg import Connection, OperationalError, errors, sql
from psycopg.rows import DictRow, dict_row
from psycopg_pool import ConnectionPool, PoolTimeout
from pydantic import SecretStr
from starlette.concurrency import run_in_threadpool

DBConnection = Connection[DictRow]
DBPool = ConnectionPool[DBConnection]
Table = Literal["projects", "tickets", "comments"]


@asynccontextmanager
async def database_pool(dsn: SecretStr | None):
    if dsn is None:
        yield None
        return

    pool: DBPool = ConnectionPool(
        conninfo=dsn.get_secret_value(),
        kwargs={"row_factory": dict_row, "connect_timeout": 3, "prepare_threshold": None},
        min_size=0,
        max_size=5,
        timeout=3,
        open=False,
    )
    pool.open()
    try:
        yield pool
    finally:
        await run_in_threadpool(pool.close)


@contextmanager
def database_connection(request: Request) -> Iterator[DBConnection]:
    pool: DBPool | None = request.app.state.database
    if pool is None:
        raise HTTPException(503, "Set DATABASE_URL in the backend environment.")

    try:
        with pool.connection() as connection:
            yield connection
    except (errors.SerializationFailure, errors.DeadlockDetected) as exc:
        raise HTTPException(409, "The data changed in another request. Retry the operation.") from exc
    except errors.ForeignKeyViolation as exc:
        raise HTTPException(409, "A referenced record does not exist.") from exc
    except errors.UndefinedTable as exc:
        raise HTTPException(503, "Apply backend/schema.sql to the database.") from exc
    except (OperationalError, PoolTimeout) as exc:
        raise HTTPException(503, "The database is unavailable.") from exc


def get_database(request: Request) -> Iterator[DBConnection]:
    with database_connection(request) as connection:
        yield connection


Database = Annotated[DBConnection, Depends(get_database, scope="function")]


def reserve_draft_request(request: Request, user_id: UUID) -> None:
    window = timedelta(hours=1)
    with database_connection(request) as connection:
        connection.execute(
            "INSERT INTO public.ai_draft_limits (user_id) VALUES (%s) ON CONFLICT DO NOTHING",
            (user_id,),
        )
        row = connection.execute(
            "SELECT requested_at FROM public.ai_draft_limits WHERE user_id = %s FOR UPDATE",
            (user_id,),
        ).fetchone()
        assert row is not None
        clock = connection.execute("SELECT clock_timestamp() AS now").fetchone()
        assert clock is not None
        now = clock["now"]
        recent = [stamp for stamp in row["requested_at"] if stamp > now - window]
        if len(recent) >= 20:
            retry_after = ceil((min(recent) + window - now).total_seconds())
            raise HTTPException(
                429, "You have reached 20 AI drafts in the past hour. You can still create a ticket manually.",
                headers={"Retry-After": str(retry_after)},
            )
        connection.execute(
            "UPDATE public.ai_draft_limits SET requested_at = %s WHERE user_id = %s",
            ([*recent, now], user_id),
        )


def database_status(pool: DBPool | None) -> Literal["unconfigured", "available", "unavailable"]:
    if pool is None:
        return "unconfigured"
    try:
        with pool.connection(timeout=1) as connection:
            connection.execute("SELECT 1")
    except (OperationalError, PoolTimeout):
        return "unavailable"
    return "available"


def matching_columns(columns: dict[str, object]) -> sql.Composable:
    return sql.SQL(" AND ").join(
        sql.SQL("{} = %s").format(sql.Identifier(column)) for column in columns
    )


def list_records(
    db: DBConnection,
    table: Table,
    *,
    limit: int | None = None,
    offset: int = 0,
    **filters: object,
) -> list[DictRow]:
    query = sql.SQL("SELECT * FROM public.{}").format(sql.Identifier(table))
    parameters = list(filters.values())
    if filters:
        query += sql.SQL(" WHERE {} ").format(matching_columns(filters))
    query += sql.SQL(" ORDER BY created_at DESC, id DESC")
    if limit is not None:
        query += sql.SQL(" LIMIT %s OFFSET %s")
        parameters.extend((limit, offset))
    return db.execute(query, parameters).fetchall()


def require_record(record: DictRow | None, table: Table) -> DictRow:
    if record is None:
        resource = table.removesuffix("s").capitalize()
        raise HTTPException(404, f"{resource} not found.")
    return record


def read_record(db: DBConnection, table: Table, record_id: UUID, **scope: object) -> DictRow:
    filters = {"id": record_id, **scope}
    query = sql.SQL("SELECT * FROM public.{} WHERE {}").format(
        sql.Identifier(table), matching_columns(filters)
    )
    return require_record(db.execute(query, tuple(filters.values())).fetchone(), table)


def create_record(db: DBConnection, table: Table, data: dict[str, object]) -> DictRow:
    query = sql.SQL("INSERT INTO public.{} ({}) VALUES ({}) RETURNING *").format(
        sql.Identifier(table),
        sql.SQL(", ").join(map(sql.Identifier, data)),
        sql.SQL(", ").join(sql.Placeholder() for _ in data),
    )
    row = db.execute(query, tuple(data.values())).fetchone()
    assert row is not None
    return row


def update_record(
    db: DBConnection, table: Table, record_id: UUID, data: dict[str, object], **scope: object
) -> DictRow:
    if not data:
        return read_record(db, table, record_id, **scope)

    filters = {"id": record_id, **scope}
    assignments = sql.SQL(", ").join(
        sql.SQL("{} = %s").format(sql.Identifier(column)) for column in data
    )
    query = sql.SQL("UPDATE public.{} SET {} WHERE {} RETURNING *").format(
        sql.Identifier(table), assignments, matching_columns(filters)
    )
    row = db.execute(query, (*data.values(), *filters.values())).fetchone()
    return require_record(row, table)


def delete_record(db: DBConnection, table: Table, record_id: UUID, **scope: object) -> None:
    filters = {"id": record_id, **scope}
    query = sql.SQL("DELETE FROM public.{} WHERE {} RETURNING id").format(
        sql.Identifier(table), matching_columns(filters)
    )
    require_record(db.execute(query, tuple(filters.values())).fetchone(), table)
