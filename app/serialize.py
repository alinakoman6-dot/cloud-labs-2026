import datetime as dt
from decimal import Decimal


def _value(v):
    if isinstance(v, (dt.date, dt.datetime)):
        return v.isoformat()
    if isinstance(v, Decimal):
        return float(v)
    return v


def row(r):
    return None if r is None else {k: _value(v) for k, v in r.items()}


def rows(rs):
    return [row(r) for r in rs]
