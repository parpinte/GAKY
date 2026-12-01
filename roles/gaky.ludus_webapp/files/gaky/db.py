"""
Database access layer (PyMySQL / MariaDB).

Exposes:
  get_db()                     -> per-request connection (Flask g)
  query(sql, params, one=...)  -> SAFE parametrized query (for benign paths)
  raw(sql)                     -> UNSAFE, executes an already-built string
                                  (used by SQL-injection endpoints on purpose)
  init_schema()                -> load schema.sql + seed data
"""
import os
import pymysql
from flask import g
from config import Config


def _connect():
    kwargs = dict(
        user=Config.DB_USER,
        password=Config.DB_PASSWORD,
        database=Config.DB_NAME,
        charset="utf8mb4",
        cursorclass=pymysql.cursors.DictCursor,
        autocommit=True,
    )
    if Config.DB_SOCKET:
        kwargs["unix_socket"] = Config.DB_SOCKET
    else:
        kwargs["host"] = Config.DB_HOST
        kwargs["port"] = Config.DB_PORT
    return pymysql.connect(**kwargs)


def get_db():
    if "db" not in g:
        g.db = _connect()
    return g.db


def close_db(_exc=None):
    db = g.pop("db", None)
    if db is not None:
        try:
            db.close()
        except Exception:
            pass


def query(sql, params=None, one=False):
    """SAFE: parametrized. Use for trusted/benign code paths."""
    cur = get_db().cursor()
    cur.execute(sql, params or ())
    rows = cur.fetchall()
    cur.close()
    return (rows[0] if rows else None) if one else rows


def raw(sql):
    """UNSAFE: executes a pre-built SQL string. SQLi endpoints call this.

    Returns (rows, error_message_or_None). Errors are returned rather than
    raised so vulnerable routes can leak DB error text (error-based SQLi).
    """
    try:
        cur = get_db().cursor()
        cur.execute(sql)
        rows = cur.fetchall()
        cur.close()
        return rows, None
    except Exception as e:  # noqa: BLE001 - deliberate error disclosure
        return None, str(e)


def init_schema():
    """(Re)load schema.sql. Runs statements via a raw connection."""
    schema_path = os.path.join(Config.BASE_DIR, "schema.sql")
    with open(schema_path, "r", encoding="utf-8") as fh:
        sql = fh.read()
    conn = _connect()
    cur = conn.cursor()
    for stmt in _split_statements(sql):
        if stmt.strip():
            cur.execute(stmt)
    conn.commit()
    cur.close()
    conn.close()


def _split_statements(sql_text):
    """Naive splitter on ';' at line ends — fine for our simple schema."""
    statements, buf = [], []
    for line in sql_text.splitlines():
        stripped = line.strip()
        if stripped.startswith("--") or not stripped:
            continue
        buf.append(line)
        if stripped.endswith(";"):
            statements.append("\n".join(buf)[:-1])
            buf = []
    if buf:
        statements.append("\n".join(buf))
    return statements
