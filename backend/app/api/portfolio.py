from datetime import date

from fastapi import APIRouter, HTTPException, Request
from pydantic import BaseModel, Field

from .. import db
from ..services import broker_file, ledger, portfolio
from .common import known

router = APIRouter()


class Owned(BaseModel):
    quantity: float = Field(gt=0, le=1e9)
    price: float = Field(gt=0, le=1e7)


class Bought(Owned):
    symbol: str


class Sold(Owned):
    date: date


class OldSale(Sold):
    symbol: str
    buy_price: float = Field(gt=0, le=1e7)


class Received(BaseModel):
    symbol: str
    date: date
    total: float = Field(gt=0, le=1e10)


class Many(BaseModel):
    rows: list[Bought] = Field(min_length=1, max_length=1000)


@router.get("/portfolio")
def show():
    with db.session() as con:
        return portfolio.view(con)


@router.post("/portfolio")
def add(body: Bought):
    with db.session() as con:
        ledger.buy(con, known(con, body.symbol), body.quantity, body.price)
    return {"ok": True}


@router.post("/portfolio/import")
def import_all(body: Many):
    with db.session() as con:
        for r in body.rows:
            ledger.save(con, known(con, r.symbol), r.quantity, r.price)
    return {"saved": len(body.rows)}


@router.post("/portfolio/read-file")
async def read_file(request: Request):
    """Reads a broker's file and shows what was found. Nothing is saved until the user agrees, and the file is not kept."""
    if int(request.headers.get("content-length") or 0) > broker_file.LARGEST:
        raise HTTPException(413, "That file is too large to be a holdings file")
    data = await request.body()
    with db.session() as con:
        stocks = db.rows(con, "SELECT symbol, name, isin FROM stocks WHERE active=1")
    try:
        return broker_file.read(data, stocks)
    except broker_file.Unreadable as e:
        raise HTTPException(422, str(e)) from None


@router.put("/portfolio/{symbol}")
def change(symbol: str, body: Owned):
    with db.session() as con:
        ledger.save(con, known(con, symbol), body.quantity, body.price)
    return {"ok": True}


@router.delete("/portfolio/{symbol}")
def remove(symbol: str):
    with db.session() as con:
        ledger.remove(con, symbol.upper())
    return {"ok": True}


# ---- sold shares and dividends ----
def past(day: date) -> str:
    """A day that has already come, as text."""
    if not "1990" <= day.isoformat() <= ledger.today():
        raise HTTPException(422, "The date cannot be in the future")
    return day.isoformat()


@router.get("/portfolio/history")
def history():
    with db.session() as con:
        return ledger.history(con)


@router.post("/portfolio/{symbol}/sell")
def sell(symbol: str, body: Sold):
    try:
        with db.session() as con:
            ledger.sell(con, symbol.upper(), body.quantity, body.price, past(body.date))
    except ledger.Wrong as e:
        raise HTTPException(422, str(e)) from None
    return {"ok": True}


@router.post("/portfolio/sales")
def add_sale(body: OldSale):
    with db.session() as con:
        ledger.add_sale(con, known(con, body.symbol), body.quantity, body.buy_price, body.price, past(body.date))
    return {"ok": True}


@router.delete("/portfolio/sales/{number}")
def undo_sale(number: int):
    try:
        with db.session() as con:
            ledger.undo_sale(con, number)
    except ledger.Wrong as e:
        raise HTTPException(404, str(e)) from None
    return {"ok": True}


@router.post("/portfolio/dividends")
def add_dividend(body: Received):
    with db.session() as con:
        ledger.add_dividend(con, known(con, body.symbol), past(body.date), body.total)
    return {"ok": True}


@router.delete("/portfolio/dividends/{number}")
def remove_dividend(number: int):
    with db.session() as con:
        ledger.remove_dividend(con, number)
    return {"ok": True}
