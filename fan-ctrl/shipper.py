#!/usr/bin/env python3
import pprint
import sqlite3
import psycopg
import os
import time
import datetime as dt
from zoneinfo import ZoneInfo
from contextlib import closing
from typing import List, Tuple
import logging


BATCH_SIZE = 2000
SLEEP_SECONDS = 10

# Purge policy (age-based only)
RETENTION = dt.timedelta(hours=24)     # keep last 24h
SAFETY    = dt.timedelta(minutes=10)   # cushion for minor clock drift
PURGE_BATCH = 3600                     # rows per delete chunk
PURGE_MAX_BATCHES = 10                 # cap work per iteration

COLUMNS = ("ts", "q_avg", "temp", "pressure1", "pressure2", "pid_out", "demanded_rpm", "cmd_rpm", "command",
           "remarks")  # order matters
col_placeholders = ", ".join(["%s"] * len(COLUMNS))


# ==== STATE ====
def get_last_ts():
    try:
        with open(STATE_FILE) as f:
            return f.read().strip()
    except FileNotFoundError:
        return None


def save_last_ts(ts: str):
    with open(STATE_FILE, "w") as f:
        f.write(ts)


# ==== SQLITE ====
def read_new_rows_sqlite(conn: sqlite3.Connection, last_ts: str) -> List[sqlite3.Row]:
    q = f"""
        SELECT {", ".join(COLUMNS)}
        FROM {SQLITE_TABLE}
        WHERE (? IS NULL OR ts > ?)
        ORDER BY ts ASC
        LIMIT ?
    """
    return conn.execute(q, (last_ts, last_ts, BATCH_SIZE)).fetchall()


# ==== POSTGRES ====
def ship_batch_pg(pg_conn, rows: List[sqlite3.Row]) -> int:
    if not rows:
        return 0
    payload: List[Tuple] = [tuple(r[c] for c in COLUMNS) for r in rows]
    with pg_conn.cursor() as cur:
        insert_sql = f"""
            INSERT INTO {PG_TABLE} ({", ".join(COLUMNS)})
            VALUES ({col_placeholders} )
            ON CONFLICT (ts) DO NOTHING
            """
        cur.executemany(insert_sql, payload)
    pg_conn.commit()
    return len(rows)


def purge_sqlite_by_age(db_path: str, cutoff_iso: str, batch_size: int, max_batches: int) -> int:
    """Age based purging. Deletes rows with ts <= cutoff, in chunks."""
    total = 0
    with closing(sqlite3.connect(db_path, timeout=5.0)) as conn:
        conn.execute("PRAGMA journal_mode=WAL;")
        conn.execute("PRAGMA synchronous=NORMAL;")
        conn.execute("PRAGMA busy_timeout=4000;")
        for _ in range(max_batches):
            with conn:  # short transaction
                del_sql = f"""
                    WITH to_del AS (    
                      SELECT ts
                      FROM {SQLITE_TABLE}
                      WHERE ts <= ?
                      ORDER BY ts ASC
                      LIMIT ?
                    )
                    DELETE FROM {SQLITE_TABLE}
                    WHERE ts IN (SELECT ts FROM to_del);
                """
                conn.execute(del_sql, (cutoff_iso, batch_size))
                deleted = conn.execute("SELECT changes()").fetchone()[0]
            total += deleted
            if deleted == -1 or deleted < batch_size:
                break
        # reclaim gradually
        conn.execute("PRAGMA incremental_vacuum;")
    return total


def init_pg_schema(
    dsn: str,
    table: str,
    use_timescale: bool = True
) -> None:
    """
    Connects to PostgreSQL and ensures the target table and (optionally) TimescaleDB hypertable exist.

    - dsn: psycopg connection string, e.g. "postgresql://user:pass@localhost:5432/devdb"
    - table: table name to (create and) use.
    - use_timescale: if True, ensures timescaledb extension and creates a hypertable on 'ts'.
    """
    logging.debug(f"Initializing PostgreSQL schema for table '{table}'...")
    with psycopg.connect(dsn, autocommit=True) as conn:
        with conn.cursor() as cur:
            if use_timescale:
                # Safe even if already installed
                cur.execute("CREATE EXTENSION IF NOT EXISTS timescaledb;")

            create_tbl = psycopg.sql.SQL("""
                CREATE TABLE IF NOT EXISTS {table} (
                    ts              TIMESTAMPTZ PRIMARY KEY,
                    q_avg           DOUBLE PRECISION,
                    temp            DOUBLE PRECISION,
                    pressure1       DOUBLE PRECISION,
                    pressure2       DOUBLE PRECISION,
                    pid_out         DOUBLE PRECISION,
                    demanded_rpm    DOUBLE PRECISION,
                    cmd_rpm         DOUBLE PRECISION,
                    command         TEXT,
                    remarks         TEXT
                );
            """).format(tbl=psycopg.sql.Identifier(table))
            cur.execute(create_tbl)

            if use_timescale:
                cur.execute(
                    psycopg.sql.SQL("SELECT create_hypertable({tbl}, 'ts', if_not_exists => TRUE);")
                    .format(tbl=psycopg.sql.Literal(table))
                )


# Config From Environment Variables
log_level_str = os.getenv("LOG_LEVEL", "INFO").upper()
DATA_DB   = os.environ.get("DATA_DB", "../data/data.db")
PG_CONN = os.environ.get("PG_CONN", None)
STATE_FILE  = os.environ.get("STATE_FILE", "../data/shipper_last_ts.txt")
SQLITE_TABLE = os.environ.get("SQLITE_TABLE", "kiln_data")
PG_TABLE = os.environ.get("PG_TABLE", "kiln_id_fan")

# Configure logging
log_level = getattr(logging, log_level_str, logging.INFO)
logging.basicConfig(level=log_level, format="%(asctime)s [%(levelname)s] %(message)s", datefmt="%Y-%m-%dT%H:%M:%S%z")

if not PG_CONN:
    logging.error("PG_CONN not set. Exiting.")
    exit(1)

# Schema Init
try:
    with closing(psycopg.connect(PG_CONN)) as pg:
        init_pg_schema(PG_CONN, PG_TABLE, True)
except psycopg.Error as e:
    logging.error(f"[ERROR initialising table schema: {type(e).__name__} ]: {e}")
    exit(1)

logging.debug("Shipper Main loop starting.")

while True:
    try:
        # --- fetch new ---
        with closing(sqlite3.connect(DATA_DB)) as sq:
            sq.row_factory = sqlite3.Row
            last_ts = get_last_ts()
            rows = read_new_rows_sqlite(sq, last_ts)
        # --- ship ---
        if rows:
            with closing(psycopg.connect(PG_CONN)) as pg:
                sent = ship_batch_pg(pg, rows)
            if sent:
                last_sent_ts = rows[-1]["ts"]
                save_last_ts(last_sent_ts)
                logging.debug(f"Sent {sent} rows; last_ts={last_sent_ts}")
        else:
            # no new rows, sleep
            time.sleep(SLEEP_SECONDS)

        # --- purge by age only ---
        cutoff = (dt.datetime.now(dt.UTC) - RETENTION - SAFETY).isoformat(timespec='milliseconds')
        purged = purge_sqlite_by_age(DATA_DB, cutoff, PURGE_BATCH, PURGE_MAX_BATCHES)
        if purged:
            logging.debug(f"Purged {purged} rows (ts <= {cutoff})")

    except (sqlite3.Error, psycopg.Error) as e:
        logging.error(f"[ERROR: {type(e).__name__} ]: {e}")
        time.sleep(30)


