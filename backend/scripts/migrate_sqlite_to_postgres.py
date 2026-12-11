
"""
Merge local SQLite data into Neon while preserving the Neon root admin.

Run from backend:
    .\.venv\Scripts\python.exe scripts\migrate_sqlite_to_postgres.py
"""

import os
import sys
from pathlib import Path

from sqlalchemy import create_engine, select, func, update
from sqlalchemy.engine import make_url

BACKEND_DIR = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(BACKEND_DIR))

from app.core.database import Base, _normalize_db_url
import app.models  # noqa: F401, E402


def order_messages(rows):
    by_id = {r["id"]: r for r in rows}
    ordered = []
    inserted = set()
    remaining = list(rows)

    for row in rows:
        parent = row.get("reply_to_id")
        if parent is not None and parent not in by_id:
            raise RuntimeError(
                f"Message {row['id']} references missing message {parent}"
            )

    while remaining:
        ready = [
            r for r in remaining
            if r.get("reply_to_id") is None
            or r["reply_to_id"] in inserted
        ]

        if not ready:
            raise RuntimeError("Circular message reply references detected")

        for row in ready:
            ordered.append(row)
            inserted.add(row["id"])

        ready_ids = {r["id"] for r in ready}
        remaining = [r for r in remaining if r["id"] not in ready_ids]

    return ordered


def migrate():
    source_url = (
        f"sqlite:///{(BACKEND_DIR / 'konect_us.db').as_posix()}"
    )
    target_url = (
        os.environ.get("TARGET_DATABASE_URL")
        or os.environ.get("DATABASE_URL")
        or ""
    ).strip()

    if not target_url:
        raise RuntimeError("DATABASE_URL is not set")

    target_parsed = make_url(target_url)
    if not target_parsed.drivername.startswith("postgresql"):
        raise RuntimeError("Target must be PostgreSQL")

    print("Target host:", target_parsed.host)
    print("Target database:", target_parsed.database)

    source_engine = create_engine(source_url)
    target_engine = create_engine(
        _normalize_db_url(target_url),
        pool_pre_ping=True,
    )

    try:
        # Read SQLite without allowing writes.
        with source_engine.connect() as src:
            src.exec_driver_sql("PRAGMA query_only = ON")

            source_rows = {}
            source_counts = {}

            for table in Base.metadata.sorted_tables:
                rows = [
                    dict(r._mapping)
                    for r in src.execute(select(table)).fetchall()
                ]
                if table.name == "messages":
                    rows = order_messages(rows)

                source_rows[table.name] = rows
                source_counts[table.name] = len(rows)

        # Identify the local admin account.
        users_table = Base.metadata.tables["users"]
        local_admins = [
            r for r in source_rows["users"]
            if r["username"] == "admin"
        ]

        if len(local_admins) != 1:
            raise RuntimeError(
                "Expected exactly one local user named 'admin'."
            )

        local_admin = local_admins[0]
        local_admin_id = local_admin["id"]
        local_admin_email = local_admin["email"].strip().lower()

        total_source = sum(source_counts.values())
        print("Local application records:", total_source)
        print("Local admin ID:", local_admin_id)

        with target_engine.begin() as dst:

            # Find and validate the existing Neon root administrator.
            neon_admin = dst.execute(
                select(users_table).where(
                    users_table.c.username == "root_admin"
                )
            ).mappings().all()

            if len(neon_admin) != 1:
                raise RuntimeError(
                    "Could not identify exactly one Neon root_admin."
                )

            neon_admin = dict(neon_admin[0])
            neon_admin_id = neon_admin["id"]

            if neon_admin["email"].strip().lower() != local_admin_email:
                raise RuntimeError(
                    "Local admin and Neon root_admin emails do not match. "
                    "Merge cancelled."
                )

            print("Neon root admin ID:", neon_admin_id)
            print("Admin identity mapping verified.")

            # Confirm Neon contains only the expected bootstrap records.
            allowed_existing = {
                "users",
                "profiles",
                "user_preferences",
            }

            for table in Base.metadata.sorted_tables:
                count = dst.execute(
                    select(func.count()).select_from(table)
                ).scalar_one()

                if table.name not in allowed_existing and count != 0:
                    raise RuntimeError(
                        f"Unexpected existing data in {table.name}: "
                        f"{count} rows. Nothing was merged."
                    )

                if table.name == "users" and count != 1:
                    raise RuntimeError(
                        f"Expected one Neon user, found {count}."
                    )

                if table.name in ("profiles", "user_preferences"):
                    if count > 1:
                        raise RuntimeError(
                            f"Unexpected existing records in {table.name}."
                        )

                    if count == 1:
                        user_id = dst.execute(
                            select(table.c.user_id)
                        ).scalar_one()

                        if str(user_id) != str(neon_admin_id):
                            raise RuntimeError(
                                f"Existing {table.name} does not belong "
                                "to Neon root_admin."
                            )

            print("Neon bootstrap data verified.")
            print("Starting merge in one transaction...")

            for table in Base.metadata.sorted_tables:
                rows = source_rows[table.name]

                for original in rows:
                    row = dict(original)

                    # Map local admin's user record to existing Neon identity.
                    if table.name == "users":
                        if str(row["id"]) == str(local_admin_id):
                            continue

                    # Remap every foreign key that references users.
                    for fk in table.foreign_keys:
                        if fk.column.table.name == "users":
                            column_name = fk.parent.name
                            if str(row.get(column_name)) == str(local_admin_id):
                                row[column_name] = neon_admin_id

                    # Merge the local admin's profile/preferences into
                    # the existing Neon bootstrap records.
                    if table.name in ("profiles", "user_preferences"):
                        if str(row.get("user_id")) == str(neon_admin_id):
                            existing = dst.execute(
                                select(table).where(
                                    table.c.user_id == neon_admin_id
                                )
                            ).mappings().first()

                            if existing:
                                primary_keys = {
                                    c.name for c in table.primary_key.columns
                                }
                                values = {
                                    key: value
                                    for key, value in row.items()
                                    if key not in primary_keys
                                    and key != "user_id"
                                }

                                if values:
                                    dst.execute(
                                        update(table)
                                        .where(
                                            table.c.user_id == neon_admin_id
                                        )
                                        .values(**values)
                                    )
                                continue

                    # Ordinary insert: conflicts raise an error and roll
                    # back the complete transaction.
                    dst.execute(table.insert().values(**row))

                print(f"[MERGED] {table.name}: {len(rows)} source rows")

            print("\nVerifying all application table counts...")

            for table in Base.metadata.sorted_tables:
                actual = dst.execute(
                    select(func.count()).select_from(table)
                ).scalar_one()

                expected = source_counts[table.name]

                if actual != expected:
                    raise RuntimeError(
                        f"Count mismatch in {table.name}: "
                        f"expected {expected}, found {actual}."
                    )

                print(f"[VERIFIED] {table.name}: {actual}/{expected}")

        print("\nSUCCESS: Merge committed.")
        print("Total verified application records:", total_source)
        print("Neon root administrator preserved:", neon_admin_id)

    finally:
        source_engine.dispose()
        target_engine.dispose()


if __name__ == "__main__":
    confirmation = input(
        "This will merge SQLite data into Neon, mapping local admin "
        "to Neon root_admin. Type MERGE to continue: "
    )

    if confirmation == "MERGE":
        migrate()
    else:
        print("Cancelled. No changes made.")
