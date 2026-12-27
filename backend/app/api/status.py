from fastapi import APIRouter, HTTPException
from pydantic import BaseModel, Field

from .. import config, db
from ..analysis.indication import NO_DATA
from ..providers import telegram
from ..services import ingest, jobs, live, publish, scoring

router = APIRouter()


@router.get("/status")
def status():
    with db.session() as con:
        saved = {r["source"]: r for r in db.rows(con, "SELECT * FROM sources")}
        stocks = scoring.snapshots(con)
        total = db.value(con, "SELECT COUNT(*) FROM stocks WHERE active=1")
        weights = db.get_setting(con, "weights", config.DEFAULT_WEIGHTS)
        day = db.get_setting(con, "nse_last")
        unread = db.value(con, "SELECT COUNT(*) FROM alert_log WHERE id>?", (db.get_setting(con, "alerts_seen", 0),))
        fixed = db.rows(con, "SELECT DISTINCT r.symbol, s.name FROM repairs r JOIN stocks s USING(symbol) WHERE s.active=1 ORDER BY s.name")
    source = lambda key: {"ok_at": saved.get(key, {}).get("ok_at"), "error": saved.get(key, {}).get("error")}
    names = lambda test: [{"symbol": m["symbol"], "name": m["name"]} for m in stocks if test(m)]
    return {
        "api": config.API, "prices_date": day, "update": ingest.progress, "market_open": config.market_is_open(), "unread_alerts": unread,
        "sources": {"daily": source("daily"), "history": source("history"), "financials": source("financials"), "news": source("news"), "events": source("events"), "backup": source("backup"),
                    "live": {**source("live"), "on": live.enabled(), "from": live.source(), "key": bool(config.UPSTOX_TOKEN)}, "telegram": {**source("telegram"), "on": telegram.configured()},
                    "online": {**source("online"), "on": publish.enabled(), "available": publish.FOLDER.exists()}},
        "health": {"total": total, "smaller": sum(not m["in_nifty500"] for m in stocks), "thin": sum(m["thin"] and m["indication"] != NO_DATA for m in stocks), "rated": sum(m["indication"] != NO_DATA for m in stocks),
                   "old_results": names(lambda m: m["results_old"]), "no_results": names(lambda m: m["quality"] is None),
                   "repaired": fixed},
        "weights": weights,
    }


@router.post("/status/update")
def update_now():
    return {"started": jobs.start_update()}


@router.post("/status/alerts-seen")
def alerts_seen():
    with db.session() as con:
        db.set_setting(con, "alerts_seen", db.value(con, "SELECT COALESCE(MAX(id),0) FROM alert_log"))
    return {"ok": True}


@router.post("/status/test-telegram")
def test_telegram():
    if not telegram.configured():
        raise HTTPException(409, "Add TELEGRAM_BOT_TOKEN and TELEGRAM_CHAT_ID to the .env file, then restart the app")
    try:
        telegram.send("Stock Analyser is connected. Your alerts will arrive here.")
    except RuntimeError as e:
        with db.session() as con:
            db.mark_source(con, "telegram", error=str(e))
        raise HTTPException(502, str(e)) from None
    with db.session() as con:
        db.mark_source(con, "telegram")
    return {"ok": True}


class Weights(BaseModel):
    momentum: int = Field(ge=0, le=100)
    quality: int = Field(ge=0, le=100)
    valuation: int = Field(ge=0, le=100)


@router.put("/settings/weights")
def set_weights(body: Weights):
    if body.momentum + body.quality + body.valuation != 100:
        raise HTTPException(422, "The three must add up to 100%")
    scoring.reweigh(body.model_dump())
    return {"ok": True}
