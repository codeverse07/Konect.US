r"""
Safely copy all existing data from local SQLite (konect_us.db) into a target
PostgreSQL database (e.g., Neon or Supabase) without modifying the local DB or .env.

Usage (PowerShell):
  cd backend
  .\..\backend\.venv\Scripts\python.exe scripts\migrate_sqlite_to_postgres.py --target "postgresql://USER:PASS@HOST/neondb?sslmode=require"
"""

import argparse
import os
import sys
from pathlib import Path

from sqlalchemy import create_engine, select
from sqlalchemy.dialects.postgresql import insert as pg_insert

BACKEND_DIR = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(BACKEND_DIR))

from app.core.database import Base, _normalize_db_url  # noqa: E402
import app.models  # noqa: E402, F401


def _order_self_referential_rows(table_name: str, rows: list[dict]) -> list[dict]:
    if table_name != "messages" or not rows:
        return rows
    # Ensure reply targets are inserted before replies; clear dangling refs safely if missing
    by_id = {r["id"] for r in rows}
    ordered = []
    inserted = set()
    remaining = sorted(rows, key=lambda r: (r.get("created_at") is None, r.get("created_at")))
    while remaining:
        progressed = False
        next_remaining = []
        for r in remaining:
            parent_id = r.get("reply_to_id")
            if not parent_id or parent_id in inserted or parent_id not in by_id:
                if parent_id and parent_id not in by_id:
                    r = {**r, "reply_to_id": None}
                ordered.append(r)
                inserted.add(r["id"])
                progressed = True
            else:
                next_remaining.append(r)
        if not progressed:
            ordered.extend(next_remaining)
            break
        remaining = next_remaining
    return ordered


def migrate(source_url: str, target_url: str, dry_run: bool = False) -> None:
    src_norm = _normalize_db_url(source_url)
    dst_norm = _normalize_db_url(target_url)

    src_engine = create_engine(src_norm, future=True)
    dst_engine = create_engine(dst_norm, pool_pre_ping=True, future=True)

    is_pg = dst_norm.startswith("postgresql")
    if not dry_run:
        Base.metadata.create_all(bind=dst_engine)

    total_copied = 0
    with src_engine.connect() as src_conn:
        for table in Base.metadata.sorted_tables:
            raw_rows = [dict(row._mapping) for row in src_conn.execute(select(table)).fetchall()]
            rows = _order_self_referential_rows(table.name, raw_rows)
            if not rows:
                print(f"[SKIP] {table.name}: 0 rows")
                continue

            if dry_run:
                print(f"[DRY-RUN] {table.name}: would transfer {len(rows)} rows")
                total_copied += len(rows)
                continue

            with dst_engine.begin() as dst_conn:
                if is_pg:
                    for i in range(0, len(rows), 100):
                        chunk = rows[i : i + 100]
                        stmt = pg_insert(table).values(chunk).on_conflict_do_nothing()
                        dst_conn.execute(stmt)
                else:
                    for r in rows:
                        dst_conn.execute(table.insert().prefix_with("OR IGNORE").values(**r))
            print(f"[OK] {table.name}: merged {len(rows)} rows")
            total_copied += len(rows)

    print(f"Done. Total rows processed: {total_copied}")


def main() -> None:
    parser = argparse.ArgumentParser(description="Merge local SQLite konect_us.db into Neon/PostgreSQL")
    parser.add_argument(
        "--source",
        default=f"sqlite:///{(BACKEND_DIR / 'konect_us.db').as_posix()}",
        help="Source SQLite URL (read-only)",
    )
    parser.add_argument(
        "--target",
        default=os.environ.get("TARGET_DATABASE_URL", ""),
        help="Target PostgreSQL URL (e.g. postgresql://user:pass@host/neondb?sslmode=require)",
    )
    parser.add_argument("--dry-run", action="store_true", help="Inspect row counts without writing")
    args = parser.parse_args()

    if not args.dry_run and not args.target:
        parser.error("--target PostgreSQL URL is required (unless using --dry-run)")

    target = args.target or args.source
    migrate(args.source, target, dry_run=args.dry_run)


if __name__ == "__main__":
    main()
