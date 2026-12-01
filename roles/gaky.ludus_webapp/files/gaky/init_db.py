"""Load schema.sql (tables + seed) into the configured MySQL database.

Usage:
    python init_db.py
Honors the same GAKY_DB_* env vars as the app.
"""
from db import init_schema
from config import Config

if __name__ == "__main__":
    where = Config.DB_SOCKET or f"{Config.DB_HOST}:{Config.DB_PORT}"
    print(f"Initializing schema in {Config.DB_NAME} @ {where} ...")
    init_schema()
    print("Done. Seed users: admin/Password123!, jsmith/summer2025, "
          "mdupont/brussels, agent1/helpdesk")
