"""Входы сервиса: функции-обработчики, их вызывает шлюз по имени (см. HANDLERS)."""
from parcels import tracking


def handle_register(payload: dict) -> dict:
    r = tracking.register(payload.get("track", ""), payload.get("recipient", ""))
    return {"ok": r.ok, "data": r.value, "error": r.error}


def handle_status(payload: dict) -> dict:
    r = tracking.update_status(payload.get("track", ""), payload.get("status", ""))
    return {"ok": r.ok, "data": r.value, "error": r.error}


HANDLERS = {"parcels.register": handle_register, "parcels.status": handle_status}
