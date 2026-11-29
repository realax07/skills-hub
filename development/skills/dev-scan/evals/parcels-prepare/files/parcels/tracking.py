import logging
from datetime import datetime, timezone

from parcels import repo
from parcels.result import fail, ok

log = logging.getLogger("parcels.tracking")
STATUSES = ("created", "in_transit", "delivered", "returned")


def register(track: str, recipient: str):
    if not track or len(track) > 32:
        return fail("bad track")
    repo.db().execute("insert into parcels (track, status, recipient) values (?, 'created', ?)", (track, recipient))
    return ok({"track": track, "status": "created"})


def update_status(track: str, status: str):
    if status not in STATUSES:
        return fail(f"unknown status {status}")
    cur = repo.db().execute("update parcels set status = ? where track = ?", (status, track))
    if cur.rowcount == 0:
        return fail("not found")
    repo.db().execute("insert into history (track, status, at) values (?, ?, ?)", (track, status, datetime.now(timezone.utc).isoformat()))
    log.info("status %s -> %s", track, status)
    return ok({"track": track, "status": status})
