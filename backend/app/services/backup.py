"""Copies of what only the user has: shares, sales, dividends, watchlist, notes, alerts and settings.

Prices and company results are not included, because the app downloads them again. The copies are small files in a
folder of their own on this computer, outside the app's folder, and are never uploaded."""
import hashlib
import json
import logging
import math
import os
import re
import sqlite3
from datetime import date, datetime

from .. import config, db

log = logging.getLogger("backup")
APP, VERSION = "Stock Analyser backup", 1
TABLES = ("holdings", "sales", "dividends", "portfolio_days", "watchlist", "alerts", "alert_log", "screens")
SETTINGS = ("weights", "reminders")
KEEP, KEEP_BEFORE = 30, 5  # daily copies, and copies made before bringing back an older one
LARGEST = 20_000_000
NAME = re.compile(r"stock-analyser-\d{4}-\d\d-\d\d(-before-restore-\d{6})?\.json")


class Unusable(ValueError):
    """The file cannot be used. The message is shown to the user."""


# ---- what is in a copy ----
def collect(con) -> dict:
    kept = {k: db.get_setting(con, k) for k in SETTINGS}
    return {"tables": {t: db.rows(con, f"SELECT * FROM {t} ORDER BY 1") for t in TABLES}, "settings": {k: v for k, v in kept.items() if v is not None}}


def counts(data: dict) -> dict:
    t = data["tables"]
    return {"shares": len(t["holdings"]), "sales": len(t["sales"]), "dividends": sum(not d["removed"] for d in t["dividends"]),
            "watched": len(t["watchlist"]), "alerts": len(t["alerts"]), "screens": len(t["screens"])}


def worth_keeping(data: dict) -> bool:
    """False for a new or emptied app, so that an empty copy never pushes out a good one."""
    t = data["tables"]
    return bool(any(t[k] for k in ("holdings", "sales", "dividends", "watchlist", "screens")) or any(a["symbol"] for a in t["alerts"]) or data["settings"])


def _check(data: dict) -> str:
    return hashlib.sha256(json.dumps(data, sort_keys=True, ensure_ascii=False, separators=(",", ":")).encode()).hexdigest()


def pack(data: dict) -> str:
    return json.dumps({"app": APP, "version": VERSION, "made_at": config.now_ist().isoformat(timespec="seconds"), "check": _check(data), "data": data}, ensure_ascii=False, indent=1)


def unpack(raw: bytes) -> dict:
    """The whole file, after checking that it is one of ours and complete."""
    if len(raw) > LARGEST:
        raise Unusable("That file is too large to be a backup")
    try:
        found = json.loads(raw.decode("utf-8-sig"))
        ours = found["app"] == APP
    except (ValueError, KeyError, TypeError, RecursionError):
        ours = False
    if not ours:
        raise Unusable("That is not a Stock Analyser backup file")
    if found.get("version") != VERSION:
        raise Unusable("This backup was made by a newer version of the app. Update the app first")
    try:
        if found["check"] != _check(found["data"]):
            raise Unusable("This backup file is damaged or was changed. Try an older one")
        datetime.fromisoformat(found["made_at"])
        with db.session() as con:
            found["data"] = _clean(con, found["data"])
    except (KeyError, TypeError, ValueError, AttributeError) as e:
        if isinstance(e, Unusable):
            raise
        raise Unusable("This backup file is damaged. Try an older one") from None
    return found


def _clean(con, data: dict) -> dict:
    """Only known tables and columns, with values of the right kind."""
    tables = {}
    for t in TABLES:
        columns = {c["name"]: c for c in con.execute(f"PRAGMA table_info({t})")}
        tables[t] = []
        for row in data["tables"].get(t, []):  # a table added in a later version is empty in older copies
            row = {k: v for k, v in row.items() if k in columns}
            for k, v in row.items():
                text = columns[k]["type"] == "TEXT"
                if v is None:
                    good = not columns[k]["notnull"]
                elif text:
                    good = isinstance(v, str) and len(v) <= 20_000
                else:
                    good = isinstance(v, (int, float)) and not isinstance(v, bool) and math.isfinite(v)
                if not good:
                    raise ValueError(f"{t}.{k}")
                if text and v is not None and k in ("date", "as_of"):
                    date.fromisoformat(v)
                if k in ("price", "buy_price") or (k == "quantity" and t in ("holdings", "sales")):
                    if v <= 0:
                        raise ValueError(f"{t}.{k}")
            if any(c["notnull"] and c["dflt_value"] is None and k not in row for k, c in columns.items()):
                raise ValueError(t)
            if t == "alerts" and row["kind"] not in ("indication", "price_above", "price_below"):
                raise ValueError(t)
            if t == "screens" and not isinstance(json.loads(row["rules"]), list):
                raise ValueError(t)
            tables[t].append(row)
    kept = {k: v for k, v in data["settings"].items() if k in SETTINGS}
    w = kept.get("weights")
    if w is not None and (set(w) != set(config.DEFAULT_WEIGHTS) or sum(w.values()) != 100 or min(w.values()) < 0):
        raise ValueError("weights")
    if not isinstance(kept.get("reminders", True), bool):
        raise ValueError("reminders")
    return {"tables": tables, "settings": kept}


# ---- the folder ----
def _read(name: str) -> dict:
    return unpack((config.BACKUP_DIR / name).read_bytes())


def names(before_restore: bool = False) -> list[str]:
    """Newest first."""
    if not config.BACKUP_DIR.is_dir():
        return []
    found = [p.name for p in config.BACKUP_DIR.iterdir() if NAME.fullmatch(p.name)]
    return sorted((n for n in found if ("before-restore" in n) == before_restore), reverse=True)


def listed() -> list[dict]:
    out = []
    for name in names() + names(before_restore=True):
        try:
            found = _read(name)
            out.append({"name": name, "made_at": found["made_at"], "counts": counts(found["data"]), "before_restore": "before-restore" in name})
        except (OSError, Unusable) as e:
            log.warning("%s: %s", name, e)
    return sorted(out, key=lambda x: x["made_at"], reverse=True)


def _write(name: str, data: dict) -> None:
    folder = config.BACKUP_DIR
    folder.mkdir(parents=True, exist_ok=True)
    ignore = folder / ".gitignore"
    if not ignore.exists():
        ignore.write_text("*\n", encoding="ascii")  # if this folder is ever inside a git project, nothing in it is uploaded
    part = folder / (name + ".part")
    part.write_text(pack(data), encoding="utf-8")
    os.replace(part, folder / name)  # all or nothing, so a power cut cannot leave half a file
    for old in names()[KEEP:] + names(before_restore=True)[KEEP_BEFORE:]:
        (folder / old).unlink(missing_ok=True)


def save() -> bool:
    """Make today's copy, or bring it up to date. False when there is nothing of the user's own, or nothing new."""
    with db.session() as con:
        data = collect(con)
    if not worth_keeping(data):
        return False
    newest = names()[:1]
    try:
        if newest and _read(newest[0])["data"] == data:
            return False
    except (OSError, Unusable):
        pass  # a damaged copy: make a good one
    _write(f"stock-analyser-{config.now_ist():%Y-%m-%d}.json", data)
    with db.session() as con:
        db.mark_source(con, "backup")
    return True


def auto() -> None:
    try:
        save()
    except OSError as e:
        log.warning("backup: %r", e)
        with db.session() as con:
            db.mark_source(con, "backup", error=f"The copy could not be saved in {config.BACKUP_DIR} ({type(e).__name__})")


# ---- bringing it back ----
def restore(found: dict) -> bool:
    """Replace the user's own data with a copy. What was there is saved first. Returns True if the score settings changed."""
    data = found["data"]
    with db.session() as con:
        now = collect(con)
        if worth_keeping(now) and now != data:
            _write(f"stock-analyser-{config.now_ist():%Y-%m-%d}-before-restore-{config.now_ist():%H%M%S}.json", now)
        for t in TABLES:
            con.execute(f"DELETE FROM {t}")
            for row in data["tables"][t]:
                try:
                    con.execute(f"INSERT INTO {t}({','.join(row)}) VALUES({','.join('?' * len(row))})", list(row.values()))
                except sqlite3.IntegrityError:  # the same thing twice. Nothing is changed, because the session is undone
                    raise Unusable("This backup file is damaged. Try an older one") from None
        for k in SETTINGS:
            con.execute("DELETE FROM settings WHERE key=?", (k,))
            if k in data["settings"]:
                db.set_setting(con, k, data["settings"][k])
        db.set_setting(con, "seeded", True)
        db.set_setting(con, "alerts_seen", db.value(con, "SELECT COALESCE(MAX(id),0) FROM alert_log"))
        db.set_setting(con, "restored", {"at": config.now_ist().isoformat(), "from": found["made_at"]})
    return now["settings"].get("weights") != data["settings"].get("weights")


def open_database() -> None:
    """Start the database. If it is new, or too damaged to open, bring the user's own data back from the newest copy."""
    new = not config.DB_PATH.exists()
    try:
        db.init()
    except sqlite3.DatabaseError as e:
        if isinstance(e, sqlite3.OperationalError):
            raise  # busy, or the disk is full: the file itself is fine
        log.error("the database is damaged: %s", e)
        stamp = f"{config.now_ist():%Y%m%d-%H%M%S}"
        for end in ("", "-wal", "-shm"):
            old = config.DB_PATH.with_name(config.DB_PATH.name + end)
            if old.exists():
                old.rename(old.with_name(f"damaged-{stamp}-{config.DB_PATH.name}{end}"))
        db.init()
        new = True
    if new:
        for x in listed()[:1]:
            restore(_read(x["name"]))
            print(f"\n  Your shares, watchlist and settings were brought back from the backup of {x['made_at'][:10]}.")
