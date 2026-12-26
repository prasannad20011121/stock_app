"""Watchlist, alerts, saved screens and backtests."""
import json
from typing import Literal

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel, Field

from .. import config, db
from ..analysis import backtest, indicators
from ..services import scoring, screener
from .common import brief, known
from .stocks import watch_rows

router = APIRouter()


class Note(BaseModel):
    note: str = Field("", max_length=200)


@router.get("/watchlist")
def watchlist():
    with db.session() as con:
        return watch_rows(con)


@router.put("/watchlist/{symbol}")
def watch(symbol: str, body: Note | None = None):
    with db.session() as con:
        symbol = known(con, symbol)
        con.execute("INSERT INTO watchlist VALUES(?,?,?) ON CONFLICT(symbol) DO NOTHING", (symbol, "", config.now_ist().isoformat()))
        if body:
            con.execute("UPDATE watchlist SET note=? WHERE symbol=?", (body.note.strip(), symbol))
    return {"ok": True}


@router.delete("/watchlist/{symbol}")
def unwatch(symbol: str):
    with db.session() as con:
        con.execute("DELETE FROM watchlist WHERE symbol=?", (symbol.upper(),))
    return {"ok": True}


class NewAlert(BaseModel):
    kind: Literal["indication", "price_above", "price_below"]
    symbol: str | None = None
    level: float | None = Field(None, gt=0, lt=10_000_000)


class Switch(BaseModel):
    enabled: bool


@router.get("/alerts")
def alerts():
    with db.session() as con:
        return {"rules": db.rows(con, "SELECT a.*, s.name FROM alerts a LEFT JOIN stocks s USING(symbol) ORDER BY a.id"),
                "sent": db.rows(con, "SELECT l.*, s.name FROM alert_log l LEFT JOIN stocks s USING(symbol) ORDER BY l.id DESC LIMIT 100")}


@router.post("/alerts")
def add_alert(body: NewAlert):
    with db.session() as con:
        symbol = known(con, body.symbol) if body.symbol else None
        armed = 0
        if body.kind != "indication":
            if not symbol or body.level is None:
                raise HTTPException(422, "Choose a stock and a price")
            m = scoring.snapshot(con, symbol)
            if m and m["price"]:
                if body.kind == "price_above" and m["price"] >= body.level:
                    raise HTTPException(422, f"The price is already above that. It is ₹{m['price']:,.2f} now.")
                if body.kind == "price_below" and m["price"] <= body.level:
                    raise HTTPException(422, f"The price is already below that. It is ₹{m['price']:,.2f} now.")
                armed = 1
        same = db.value(con, "SELECT 1 FROM alerts WHERE kind=? AND symbol IS ? AND level IS ?", (body.kind, symbol, body.level))
        if same:
            raise HTTPException(409, "You already have this alert")
        con.execute("INSERT INTO alerts(kind,symbol,level,armed,created_at) VALUES(?,?,?,?,?)",
                    (body.kind, symbol, body.level, armed, config.now_ist().isoformat()))
    return {"ok": True}


@router.patch("/alerts/{alert_id}")
def switch_alert(alert_id: int, body: Switch):
    with db.session() as con:
        if not con.execute("UPDATE alerts SET enabled=? WHERE id=?", (int(body.enabled), alert_id)).rowcount:
            raise HTTPException(404, "That alert no longer exists")
    return {"ok": True}


@router.delete("/alerts/{alert_id}")
def delete_alert(alert_id: int):
    with db.session() as con:
        con.execute("DELETE FROM alerts WHERE id=?", (alert_id,))
    return {"ok": True}


class Rule(BaseModel):
    field: str
    op: str
    value: float | str


class Rules(BaseModel):
    rules: list[Rule] = Field(max_length=15)
    group: Literal["all", "nifty500", "nifty50", "banks", "it"] = "all"


class NewScreen(BaseModel):
    name: str = Field(min_length=1, max_length=60)
    rules: list[Rule] = Field(min_length=1, max_length=15)


def _checked(rules: list[Rule]) -> list[dict]:
    plain = [r.model_dump() for r in rules]
    try:
        screener.check(plain)
    except ValueError as e:
        raise HTTPException(422, str(e)) from None
    return plain


@router.get("/screener")
def screener_setup(group: Literal["all", "nifty500", "nifty50", "banks", "it"] = "all"):
    with db.session() as con:
        stocks = scoring.snapshots(con)
        saved = [{**s, "rules": json.loads(s["rules"])} for s in db.rows(con, "SELECT * FROM screens ORDER BY id")]
    return {"fields": [{"key": k, "label": f[0], "group": f[1], "unit": f[2]} for k, f in screener.FIELDS.items()],
            "presets": [{**p, "count": len(screener.run(stocks, p["rules"], group))} for p in screener.PRESETS], "saved": saved}


@router.post("/screener/run")
def run_screen(body: Rules):
    rules = _checked(body.rules)
    with db.session() as con:
        return [brief(m) for m in screener.run(scoring.snapshots(con), rules, body.group)]


@router.post("/screener/saved")
def save_screen(body: NewScreen):
    with db.session() as con:
        con.execute("INSERT INTO screens(name, rules) VALUES(?,?)", (body.name.strip(), json.dumps(_checked(body.rules))))
    return {"ok": True}


@router.delete("/screener/saved/{screen_id}")
def delete_screen(screen_id: int):
    with db.session() as con:
        con.execute("DELETE FROM screens WHERE id=?", (screen_id,))
    return {"ok": True}


class Test(BaseModel):
    buy: float = Field(75, ge=1, le=100)
    sell: float = Field(45, ge=0, le=99)
    start_year: int = Field(2018, ge=2010, le=2100)
    end_year: int = Field(2100, ge=2010, le=2100)
    slots: int = Field(20, ge=1, le=100)
    cost: float = Field(0.25, ge=0, le=5)


@router.get("/backtest")
def backtests():
    with db.session() as con:
        first = db.value(con, "SELECT MIN(date) FROM prices WHERE symbol=?", (config.NIFTY500,))
        last = db.value(con, "SELECT MAX(date) FROM prices WHERE symbol=?", (config.NIFTY500,))
        past = db.rows(con, "SELECT id, created_at, params, summary FROM backtests ORDER BY id DESC LIMIT 30")
    # the first year of prices is needed to work out the first 12-month score
    return {"first_year": int(first[:4]) + (2 if first[5:7] > "06" else 1) if first else None, "last_year": int(last[:4]) if last else None,
            "past": [{**p, "params": json.loads(p["params"]), "summary": json.loads(p["summary"])} for p in past]}


@router.get("/backtest/{test_id}")
def saved_backtest(test_id: int):
    with db.session() as con:
        r = db.one(con, "SELECT * FROM backtests WHERE id=?", (test_id,))
    if not r:
        raise HTTPException(404, "That test no longer exists")
    return {"id": r["id"], "created_at": r["created_at"], "params": json.loads(r["params"]), **json.loads(r["result"])}


@router.post("/backtest")
def run_backtest(body: Test):
    if body.sell >= body.buy:
        raise HTTPException(422, "The sell level must be lower than the buy level")
    if body.end_year < body.start_year:
        raise HTTPException(422, "The end year must not be before the start year")
    with db.session() as con:
        t = scoring.full_history(con)
        names = {r[0]: r[1] for r in con.execute("SELECT symbol, name FROM stocks")}
    if len(t["close"]) < 300:
        raise HTTPException(409, "Price history is still loading. Try again when the update has finished.")
    first = f"{body.start_year}-01-01"
    earliest = t["close"].index[250]
    found = indicators.compute(t["close"], t["high"], t["volume"], t["market"])
    try:
        result = backtest.run(t, indicators.momentum(found), found["volume20"], buy=body.buy, sell=body.sell, start=max(first, earliest),
                              end=f"{body.end_year}-12-31", slots=body.slots, cost=body.cost)
    except ValueError as e:
        raise HTTPException(422, str(e)) from None
    for trade in result["trades"]:
        trade["name"] = names.get(trade["symbol"], trade["symbol"])
    result["from"], result["to"] = result["curve"][0]["date"], result["curve"][-1]["date"]
    params, now = body.model_dump(), config.now_ist().isoformat()
    params["end_year"] = min(params["end_year"], int(result["to"][:4]))
    with db.session() as con:
        cur = con.execute("INSERT INTO backtests(created_at,params,summary,result) VALUES(?,?,?,?)",
                          (now, json.dumps(params), json.dumps(result["summary"]), json.dumps(result)))
        con.execute("DELETE FROM backtests WHERE id NOT IN (SELECT id FROM backtests ORDER BY id DESC LIMIT 30)")
    return {"id": cur.lastrowid, "created_at": now, "params": params, **result}
