"""Read-only release/startup check for ORM enum values accepted by PostgreSQL.

Run against the target database from the exact release image, after migrations:
python -m app.core.schema_compatibility
Never modifies a schema or silently coerces a product/status to another value.
"""
import asyncio
import json

from sqlalchemy import Enum, text


async def enum_drift(db):
    from app.core.database import Base
    import app.models  # noqa: F401 — register the release's mapped columns

    actual = {}
    for table, column, type_name, label in await db.execute(text("""
        SELECT c.relname, a.attname, t.typname, e.enumlabel
        FROM pg_class c JOIN pg_namespace n ON n.oid=c.relnamespace
        JOIN pg_attribute a ON a.attrelid=c.oid AND a.attnum>0 AND NOT a.attisdropped
        JOIN pg_type t ON t.oid=a.atttypid
        LEFT JOIN pg_enum e ON e.enumtypid=t.oid
        WHERE n.nspname=current_schema() AND c.relkind IN ('r', 'p')
    """)):
        record = actual.setdefault((table, column), {'type': type_name, 'values': set()})
        if label is not None:
            record['values'].add(label)
    issues = []
    for table in Base.metadata.sorted_tables:
        for column in table.columns:
            enum = column.type
            if not isinstance(enum, Enum) or not enum.native_enum:
                continue
            record = actual.get((table.name, column.name), {})
            missing = sorted(set(enum.enums) - record.get('values', set()))
            if missing or record.get('type') != enum.name:
                issues.append({'table': table.name, 'column': column.name, 'expected_type': enum.name,
                    'actual_type': record.get('type'), 'missing_values': missing})
    return issues


async def assert_compatible(db):
    issues = await enum_drift(db)
    if issues:
        raise RuntimeError('Database enum migration required: ' + json.dumps(issues, sort_keys=True))


async def main():
    from app.core.database import async_session_maker, engine
    try:
        async with async_session_maker() as db:
            await db.execute(text('SET TRANSACTION READ ONLY'))
            await assert_compatible(db)
        print('Database enum compatibility: OK')
    finally:
        await engine.dispose()


if __name__ == '__main__':
    asyncio.run(main())
