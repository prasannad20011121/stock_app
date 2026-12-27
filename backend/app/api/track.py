from typing import Literal

from fastapi import APIRouter

from .. import db
from ..services import ingest, track

router = APIRouter()


@router.get("/track")
def show():
    with db.session() as con:
        found = db.get_setting(con, track.STUDY)
        return {"study": found, "verdict": track.verdict(found), "due": track.due(con), "running": ingest.progress["running"] and ingest.progress["step"] == track.STEP, "own": track.own_record(con)}


@router.get("/track/changes")
def changes(stocks: Literal["nifty500", "all"] = "nifty500"):
    with db.session() as con:
        return track.changes(con, stocks == "nifty500")
