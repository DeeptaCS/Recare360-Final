"""Create the database if missing, apply Alembic migrations, verify connectivity.

Run:  python -m scripts.init_db
"""
import sys
from pathlib import Path

from alembic import command
from alembic.config import Config

from app.core.db import TROUBLESHOOTING, check_connection, ensure_database_exists


def main():
    try:
        ensure_database_exists()
        check_connection()
    except Exception as e:  # noqa: BLE001
        print(f"ERROR: {e}\n{TROUBLESHOOTING}", file=sys.stderr)
        sys.exit(1)
    cfg = Config(str(Path(__file__).resolve().parents[1] / "alembic.ini"))
    cfg.set_main_option("script_location", str(Path(__file__).resolve().parents[1] / "alembic"))
    command.upgrade(cfg, "head")
    print("Database ready and migrated to head.")


if __name__ == "__main__":
    main()
