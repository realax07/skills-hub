import sqlite3

from parcels import settings

_db = None


def db():
    global _db
    if _db is None:
        _db = sqlite3.connect(settings.get("DB", ":memory:"))
        _db.execute("create table if not exists parcels (track text primary key, status text, recipient text)")
        _db.execute("create table if not exists history (track text, status text, at text)")
    return _db


def reset():
    global _db
    _db = None
