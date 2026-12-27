from fastapi import APIRouter, HTTPException, Request
from pydantic import BaseModel, Field

from .. import db
from ..services import broker_file, portfolio
from .common import known

router = APIRouter()


class Owned(BaseModel):
    quantity: float = Field(gt=0, le=1e9)
    price: float = Field(gt=0, le=1e7)


class Bought(Owned):
    symbol: str


class Many(BaseModel):
    rows: list[Bought] = Field(min_length=1, max_length=1000)


@router.get("/portfolio")
def show():
    with db.session() as con:
        return portfolio.view(con)


@router.post("/portfolio")
def add(body: Bought):
    with db.session() as con:
        portfolio.buy(con, known(con, body.symbol), body.quantity, body.price)
    return {"ok": True}


@router.post("/portfolio/import")
def import_all(body: Many):
    with db.session() as con:
        for r in body.rows:
            portfolio.save(con, known(con, r.symbol), r.quantity, r.price)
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
        portfolio.save(con, known(con, symbol), body.quantity, body.price)
    return {"ok": True}


@router.delete("/portfolio/{symbol}")
def remove(symbol: str):
    with db.session() as con:
        con.execute("DELETE FROM holdings WHERE symbol=?", (symbol.upper(),))
    return {"ok": True}
