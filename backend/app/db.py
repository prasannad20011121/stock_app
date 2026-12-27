"""SQLite storage. One file, no server to install."""
import json
import sqlite3
from contextlib import contextmanager

from . import config

SCHEMA = """
CREATE TABLE IF NOT EXISTS stocks(
  symbol TEXT PRIMARY KEY, name TEXT NOT NULL, industry TEXT NOT NULL, isin TEXT,
  in_nifty50 INTEGER NOT NULL DEFAULT 0, active INTEGER NOT NULL DEFAULT 1);
CREATE TABLE IF NOT EXISTS prices(
  symbol TEXT NOT NULL, date TEXT NOT NULL, open REAL, high REAL, low REAL, close REAL NOT NULL,
  volume REAL, delivery_pct REAL, PRIMARY KEY(symbol, date)) WITHOUT ROWID;
CREATE INDEX IF NOT EXISTS prices_date ON prices(date);
CREATE TABLE IF NOT EXISTS splits(symbol TEXT, date TEXT, ratio REAL, checked INTEGER NOT NULL DEFAULT 0, PRIMARY KEY(symbol, date)) WITHOUT ROWID;
CREATE TABLE IF NOT EXISTS shares(symbol TEXT PRIMARY KEY, date TEXT NOT NULL, count REAL NOT NULL);
CREATE TABLE IF NOT EXISTS repairs(symbol TEXT, date TEXT, factor REAL, reason TEXT, PRIMARY KEY(symbol, date)) WITHOUT ROWID;
CREATE TABLE IF NOT EXISTS financials(
  symbol TEXT, period TEXT, as_of TEXT, metric TEXT, value REAL,
  PRIMARY KEY(symbol, period, metric, as_of)) WITHOUT ROWID;
CREATE TABLE IF NOT EXISTS accounts(symbol TEXT PRIMARY KEY, read_at TEXT NOT NULL, currency TEXT NOT NULL, data TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS fetches(
  symbol TEXT, kind TEXT, ok_at TEXT, error TEXT, PRIMARY KEY(symbol, kind)) WITHOUT ROWID;
CREATE TABLE IF NOT EXISTS scores(
  symbol TEXT, date TEXT, quality REAL, valuation REAL, momentum REAL, overall REAL,
  indication TEXT NOT NULL, above_200 INTEGER, PRIMARY KEY(symbol, date)) WITHOUT ROWID;
CREATE INDEX IF NOT EXISTS scores_date ON scores(date);
CREATE TABLE IF NOT EXISTS calls(symbol TEXT, date TEXT, indication TEXT NOT NULL, was TEXT, overall REAL, PRIMARY KEY(symbol, date)) WITHOUT ROWID;
CREATE INDEX IF NOT EXISTS calls_by_date ON calls(date);
CREATE TABLE IF NOT EXISTS call_days(date TEXT PRIMARY KEY, live INTEGER NOT NULL);
CREATE TABLE IF NOT EXISTS snapshots(symbol TEXT PRIMARY KEY, date TEXT NOT NULL, data TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS news(symbol TEXT PRIMARY KEY, fetched_at TEXT NOT NULL, items TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS events(symbol TEXT, date TEXT, kind TEXT, title TEXT, detail TEXT NOT NULL DEFAULT '', amount REAL, period TEXT, source TEXT NOT NULL, PRIMARY KEY(symbol, date, kind, title)) WITHOUT ROWID;
CREATE INDEX IF NOT EXISTS events_by_date ON events(date);
CREATE TABLE IF NOT EXISTS watchlist(symbol TEXT PRIMARY KEY, note TEXT NOT NULL DEFAULT '', added_at TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS holdings(symbol TEXT PRIMARY KEY, quantity REAL NOT NULL, price REAL NOT NULL, as_of TEXT NOT NULL, added_at TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS sales(id INTEGER PRIMARY KEY, symbol TEXT NOT NULL, date TEXT NOT NULL, quantity REAL NOT NULL, buy_price REAL NOT NULL, price REAL NOT NULL, from_list INTEGER NOT NULL, added_at TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS dividends(id INTEGER PRIMARY KEY, symbol TEXT NOT NULL, date TEXT NOT NULL, per_share REAL, quantity REAL, total REAL NOT NULL, source TEXT NOT NULL, removed INTEGER NOT NULL DEFAULT 0);
CREATE UNIQUE INDEX IF NOT EXISTS dividends_counted_once ON dividends(symbol, date) WHERE source='auto';
CREATE TABLE IF NOT EXISTS portfolio_days(date TEXT PRIMARY KEY, paid REAL NOT NULL, value REAL NOT NULL);
CREATE TABLE IF NOT EXISTS alerts(
  id INTEGER PRIMARY KEY, kind TEXT NOT NULL, symbol TEXT, level REAL, enabled INTEGER NOT NULL DEFAULT 1,
  armed INTEGER NOT NULL DEFAULT 0, created_at TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS alert_log(
  id INTEGER PRIMARY KEY, sent_at TEXT NOT NULL, symbol TEXT NOT NULL, kind TEXT NOT NULL, title TEXT NOT NULL,
  message TEXT NOT NULL, tone TEXT NOT NULL, delivery TEXT NOT NULL, dedupe TEXT UNIQUE);
CREATE TABLE IF NOT EXISTS screens(id INTEGER PRIMARY KEY, name TEXT NOT NULL, rules TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS backtests(id INTEGER PRIMARY KEY, created_at TEXT, params TEXT, summary TEXT, result TEXT);
CREATE TABLE IF NOT EXISTS sources(source TEXT PRIMARY KEY, ok_at TEXT, error TEXT, note TEXT);
CREATE TABLE IF NOT EXISTS settings(key TEXT PRIMARY KEY, value TEXT NOT NULL);
"""


# Columns added after the first version. Databases made earlier get them when the app starts.
ADDED = [("stocks", "business", "TEXT"), ("stocks", "in_nifty500", "INTEGER NOT NULL DEFAULT 1"), ("stocks", "series", "TEXT NOT NULL DEFAULT 'EQ'"),
         ("fetches", "tried_at", "TEXT"), ("scores", "held", "INTEGER")]


def connect() -> sqlite3.Connection:
    config.DATA_DIR.mkdir(parents=True, exist_ok=True)
    con = sqlite3.connect(config.DB_PATH, timeout=30)
    con.row_factory = sqlite3.Row
    try:
        con.execute("PRAGMA journal_mode=WAL")
        con.execute("PRAGMA synchronous=NORMAL")
    except sqlite3.Error:
        con.close()  # a damaged file must not stay open, or it cannot be moved aside
        raise
    return con


def init() -> None:
    with session() as con:
        con.executescript(SCHEMA)
        for table, column, kind in ADDED:
            if column not in {r["name"] for r in con.execute(f"PRAGMA table_info({table})")}:
                con.execute(f"ALTER TABLE {table} ADD COLUMN {column} {kind}")
        if not con.execute("SELECT 1 FROM alerts").fetchone() and get_setting(con, "seeded") is None:
            con.execute(
                "INSERT INTO alerts(kind, created_at) VALUES('indication', ?)", (config.now_ist().isoformat(),))
            set_setting(con, "seeded", True)


@contextmanager
def session():
    """A connection that commits on success, rolls back on error, and always closes."""
    con = connect()
    try:
        yield con
        con.commit()
    except BaseException:
        con.rollback()
        raise
    finally:
        con.close()


def rows(con, sql, args=()) -> list[dict]:
    return [dict(r) for r in con.execute(sql, args)]


def one(con, sql, args=()) -> dict | None:
    r = con.execute(sql, args).fetchone()
    return dict(r) if r else None


def value(con, sql, args=()):
    r = con.execute(sql, args).fetchone()
    return r[0] if r else None


def get_setting(con, key, default=None):
    r = con.execute("SELECT value FROM settings WHERE key=?", (key,)).fetchone()
    return json.loads(r[0]) if r else default


def set_setting(con, key, val) -> None:
    con.execute("INSERT INTO settings VALUES(?,?) ON CONFLICT(key) DO UPDATE SET value=excluded.value",
                (key, json.dumps(val)))


def mark_source(con, source, *, error=None, note=None) -> None:
    """Record that a source worked (error=None) or failed. A failure keeps the last good time."""
    if error is None:
        con.execute("INSERT INTO sources VALUES(?,?,NULL,?) ON CONFLICT(source) DO UPDATE SET "
                    "ok_at=excluded.ok_at, error=NULL, note=excluded.note",
                    (source, config.now_ist().isoformat(), note))
    else:
        con.execute("INSERT INTO sources VALUES(?,NULL,?,?) ON CONFLICT(source) DO UPDATE SET "
                    "error=excluded.error", (source, str(error)[:300], note))
