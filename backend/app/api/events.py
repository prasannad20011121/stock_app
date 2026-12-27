from typing import Literal

from fastapi import APIRouter
from pydantic import BaseModel

from .. import db
from ..services import events, ingest, portfolio, scoring

router = APIRouter()


@router.get("/events")
def calendar(stocks: Literal["nifty500", "all"] = "nifty500"):
    """From the first day of this month onwards. Shares the user owns or watches are always included."""
    now = events.today()
    with db.session() as con:
        owned = {h["symbol"]: h["quantity"] for h in portfolio.holdings(con)}
        watched = {r[0] for r in con.execute("SELECT symbol FROM watchlist")}
        facts = {m["symbol"]: m for m in scoring.snapshots(con)}
        found = events.between(con, now.replace(day=1), None, owned)
        read, due = db.get_setting(con, "reports_read"), ingest.reports_due(con)
        reminders = db.get_setting(con, "reminders", True)
    out = []
    for e in found:
        m = facts.get(e["symbol"], {})
        mine = e["owned"] or e["symbol"] in watched
        if mine or stocks == "all" or m.get("in_nifty500"):
            out.append({**e, "watched": e["symbol"] in watched, "size": m.get("market_cap"), "indication": m.get("indication"), "overall": m.get("overall")})
    # on a busy day the user's own shares come first, then the largest companies
    out.sort(key=lambda e: (e["date"], not e["owned"], not e["watched"], -(e["size"] or 0), e["name"]))
    return {"today": now.isoformat(), "read": read, "loading": due and ingest.progress["running"], "reminders": reminders, "events": out}


class On(BaseModel):
    on: bool


@router.put("/events/reminders")
def set_reminders(body: On):
    with db.session() as con:
        db.set_setting(con, "reminders", body.on)
    return {"ok": True}
