"""
Static dataset loader.

The dashboard ships one file -- data/l2m_slim.csv.gz -- and inflates it into an
in-memory SQLite database on first use. That keeps every endpoint's SQL unchanged
while removing the need for a writable filesystem, which serverless hosts don't
provide.

The load runs once per process, so only a cold start pays for it.
"""

import csv
import gzip
import sqlite3
import threading
from pathlib import Path

DATA_PATH = Path(__file__).resolve().parent.parent / "data" / "l2m_slim.csv.gz"
TABLE = "l2m"

# A named shared-cache in-memory database, so every thread's connection sees the
# same single copy of the data. Handing one connection to all threads instead
# corrupts results under the parallel fetches the dashboard issues on load.
_DB_URI = "file:l2m_dataset?mode=memory&cache=shared"

# Indexes covering the filters and GROUP BYs the endpoints use. The dataset is a
# read-only snapshot, so these are built once and never maintained. The composite
# (call, type2) serves /api/call-types, which backs the default landing tab.
_INDEXES = [
    ("season",),
    ("decision",),
    ("committing_team",),
    ("disadvantaged_team",),
    ("call", "type2"),
]

# An in-memory database lives only as long as a connection to it is open, so this
# one is held for the process lifetime to keep the loaded data alive.
_keeper: sqlite3.Connection | None = None
_lock = threading.Lock()
_local = threading.local()


def _connect() -> sqlite3.Connection:
    conn = sqlite3.connect(_DB_URI, uri=True)
    conn.row_factory = sqlite3.Row
    return conn


def _load() -> sqlite3.Connection:
    conn = _connect()
    with gzip.open(DATA_PATH, "rt", encoding="utf-8", newline="") as f:
        reader = csv.reader(f)
        columns = next(reader)

        # Every column is declared TEXT to match the original schema exactly --
        # notably `gid`, whose leading zeros a numeric affinity would strip.
        cols_sql = ", ".join(f'"{c}" TEXT' for c in columns)
        conn.execute(f"CREATE TABLE {TABLE} ({cols_sql})")
        placeholders = ", ".join("?" * len(columns))
        conn.executemany(f"INSERT INTO {TABLE} VALUES ({placeholders})", reader)

    for columns in _INDEXES:
        name = "idx_" + "_".join(columns)
        cols_sql = ", ".join(f'"{c}"' for c in columns)
        conn.execute(f'CREATE INDEX "{name}" ON {TABLE}({cols_sql})')
    conn.commit()
    return conn


def get_db() -> sqlite3.Connection:
    """Return this thread's connection to the dataset, loading it on first use.

    Each thread gets its own connection onto one shared in-memory database, so
    there is a single copy of the data but no cursor state shared across threads.
    Callers must not close the connection they get back.
    """
    global _keeper
    # The dashboard opens with a Promise.all of parallel fetches, so several
    # requests can reach a cold process at once. Without the lock each would
    # build its own copy of the dataset and all but one would be discarded.
    if _keeper is None:
        with _lock:
            if _keeper is None:
                _keeper = _load()

    conn = getattr(_local, "conn", None)
    if conn is None:
        conn = _connect()
        _local.conn = conn
    return conn
