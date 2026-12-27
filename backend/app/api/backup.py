from fastapi import APIRouter, HTTPException, Request, Response
from fastapi.concurrency import run_in_threadpool

from .. import config, db
from ..services import backup, scoring

router = APIRouter()


@router.get("/backup")
def show():
    with db.session() as con:
        data = backup.collect(con)
        saved = db.one(con, "SELECT ok_at, error FROM sources WHERE source='backup'") or {}
        restored = db.get_setting(con, "restored")
    return {"folder": str(config.BACKUP_DIR), "now": backup.counts(data), "something": backup.worth_keeping(data), "files": backup.listed(),
            "error": saved.get("error"), "restored": restored}


@router.get("/backup/file")
def download():
    """The user's own data as it is now, to keep on a USB drive or another computer."""
    with db.session() as con:
        data = backup.collect(con)
    if not backup.worth_keeping(data):
        raise HTTPException(409, "There is nothing of your own to save yet")
    name = f"stock-analyser-{config.now_ist():%Y-%m-%d}.json"
    return Response(backup.pack(data), media_type="application/json", headers={"Content-Disposition": f'attachment; filename="{name}"', "Cache-Control": "no-store"})


async def _file(request: Request, name: str | None) -> dict:
    try:
        if name is not None:
            if name not in backup.names() + backup.names(before_restore=True):
                raise HTTPException(404, "That backup is no longer in the folder")
            return backup._read(name)
        if int(request.headers.get("content-length") or 0) > backup.LARGEST:
            raise backup.Unusable("That file is too large to be a backup")
        return backup.unpack(await request.body())
    except backup.Unusable as e:
        raise HTTPException(422, str(e)) from None


@router.post("/backup/read")
async def read(request: Request):
    """What is in a file the user chose. Nothing changes yet."""
    found = await _file(request, None)
    return {"made_at": found["made_at"], "counts": backup.counts(found["data"])}


@router.post("/backup/restore")
async def restore(request: Request, name: str | None = None):
    """Bring back a copy from the folder (name), or the file sent with the request."""
    found = await _file(request, name)

    def work():  # not in the server's main thread, because working out the scores again can take a few seconds
        if backup.restore(found):
            scoring.reweigh(found["data"]["settings"].get("weights", config.DEFAULT_WEIGHTS))
    try:
        await run_in_threadpool(work)
    except backup.Unusable as e:
        raise HTTPException(422, str(e)) from None
    return {"ok": True, "counts": backup.counts(found["data"])}
