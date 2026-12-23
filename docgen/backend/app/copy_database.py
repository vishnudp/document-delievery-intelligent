"""Moves an installation from SQLite to PostgreSQL: `python -m app.copy_database postgresql+psycopg://USER:PASSWORD@HOST/NAME`.

Reads the database of backend/.env (DATABASE_URL) and writes everything into an empty one. The old one is not changed. Stop the app first,
so nothing is written in between; afterwards set DATABASE_URL to the new address and start it. Files (storage, secrets.key) stay where they are.
"""
from __future__ import annotations

import sys

from sqlalchemy import Engine, func, inspect, select

from app import models  # noqa: F401  (registers the tables)
from app.config import settings
from app.db import Base, make_engine
from app.migrate import upgrade_to_head

ROWS = 500


def copy(old: Engine, new: Engine) -> dict[str, int]:
    """Rows by table. ValueError when the new database is not empty or the two do not hold the same afterwards."""
    if inspect(new).get_table_names():
        raise ValueError("The new database is not empty. Create an empty one.")
    upgrade_to_head(old)
    upgrade_to_head(new)
    done = {}
    with old.connect() as a, new.begin() as b:
        for t in reversed(Base.metadata.sorted_tables):      # what the migrations put in
            b.execute(t.delete())
        for t in Base.metadata.sorted_tables:
            n = 0
            for part in a.execution_options(stream_results=True).execute(select(t)).partitions(ROWS):
                b.execute(t.insert(), [dict(r._mapping) for r in part])
                n += len(part)
            if n != b.scalar(select(func.count()).select_from(t)):
                raise ValueError(f"{t.name} was not copied completely. Nothing was saved.")
            done[t.name] = n
    return done


def main() -> None:
    if len(sys.argv) != 2 or not sys.argv[1].startswith("postgresql"):
        sys.exit("Use: python -m app.copy_database postgresql+psycopg://USER:PASSWORD@HOST/NAME")
    try:
        done = copy(make_engine(settings.database_url), make_engine(sys.argv[1]))
    except ValueError as e:
        sys.exit(str(e))
    print("\n".join(f"{n:>8}  {t}" for t, n in done.items() if n))
    print("Copied. Set DATABASE_URL in backend/.env to the new address and start the app.")


if __name__ == "__main__":
    main()
