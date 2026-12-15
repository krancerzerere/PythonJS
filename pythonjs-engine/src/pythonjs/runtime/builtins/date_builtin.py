"""Built-in Date constructor and Date.prototype methods."""

from __future__ import annotations

import datetime
import math
import time
from typing import Any, List

from ..conversions import to_number, to_string
from ..errors import make_js_error
from ..functions import JSNativeFunction
from ..objects import JSObject
from ..values import UNDEFINED, is_number, is_string, is_undefined


class JSDate(JSObject):
    """JavaScript Date backed by UTC epoch milliseconds (float or NaN)."""

    def __init__(self, timestamp_ms: float, prototype: Any = None) -> None:
        super().__init__(prototype=prototype)
        self.timestamp_ms = timestamp_ms

    def _dt_utc(self) -> datetime.datetime:
        return datetime.datetime.fromtimestamp(self.timestamp_ms / 1000.0, tz=datetime.timezone.utc)

    def _dt_local(self) -> datetime.datetime:
        return datetime.datetime.fromtimestamp(self.timestamp_ms / 1000.0)


def _parse_date_str(s: str) -> float:
    s = s.strip()
    if s.endswith("Z"):
        s_iso = s[:-1] + "+00:00"
    else:
        s_iso = s
    try:
        dt = datetime.datetime.fromisoformat(s_iso)
        if dt.tzinfo is None:
            dt = dt.replace(tzinfo=datetime.timezone.utc)
        return dt.timestamp() * 1000.0
    except ValueError:
        return float("nan")


def install_date_builtins(interp: Any) -> None:
    fn_proto = interp.function_prototype
    date_proto = JSObject(prototype=interp.object_prototype)

    def _req_date(t: Any, i: Any) -> JSDate:
        if isinstance(t, JSDate):
            return t
        raise make_js_error("TypeError", "this is not a Date object", i)

    def to_iso(t: Any, a: List[Any], i: Any) -> str:
        d = _req_date(t, i)
        if math.isnan(d.timestamp_ms):
            raise make_js_error("RangeError", "Invalid time value", i)
        dt = d._dt_utc()
        ms = dt.microsecond // 1000
        return dt.strftime("%Y-%m-%dT%H:%M:%S") + f".{ms:03d}Z"

    def to_str(t: Any, a: List[Any], i: Any) -> str:
        d = _req_date(t, i)
        if math.isnan(d.timestamp_ms):
            return "Invalid Date"
        return d._dt_local().strftime("%a %b %d %Y %H:%M:%S GMT%z")

    methods = {
        "getTime": (lambda t, a, i: _req_date(t, i).timestamp_ms, 0),
        "valueOf": (lambda t, a, i: _req_date(t, i).timestamp_ms, 0),
        "setTime": (lambda t, a, i: setattr(_req_date(t, i), "timestamp_ms", to_number(a[0] if a else UNDEFINED, i)) or _req_date(t, i).timestamp_ms, 1),
        "getFullYear": (lambda t, a, i: float(_req_date(t, i)._dt_local().year) if not math.isnan(_req_date(t, i).timestamp_ms) else float("nan"), 0),
        "getMonth": (lambda t, a, i: float(_req_date(t, i)._dt_local().month - 1) if not math.isnan(_req_date(t, i).timestamp_ms) else float("nan"), 0),
        "getDate": (lambda t, a, i: float(_req_date(t, i)._dt_local().day) if not math.isnan(_req_date(t, i).timestamp_ms) else float("nan"), 0),
        "getDay": (lambda t, a, i: float((_req_date(t, i)._dt_local().weekday() + 1) % 7) if not math.isnan(_req_date(t, i).timestamp_ms) else float("nan"), 0),
        "getHours": (lambda t, a, i: float(_req_date(t, i)._dt_local().hour) if not math.isnan(_req_date(t, i).timestamp_ms) else float("nan"), 0),
        "getMinutes": (lambda t, a, i: float(_req_date(t, i)._dt_local().minute) if not math.isnan(_req_date(t, i).timestamp_ms) else float("nan"), 0),
        "getSeconds": (lambda t, a, i: float(_req_date(t, i)._dt_local().second) if not math.isnan(_req_date(t, i).timestamp_ms) else float("nan"), 0),
        "getMilliseconds": (lambda t, a, i: float(_req_date(t, i)._dt_local().microsecond // 1000) if not math.isnan(_req_date(t, i).timestamp_ms) else float("nan"), 0),
        "getUTCFullYear": (lambda t, a, i: float(_req_date(t, i)._dt_utc().year) if not math.isnan(_req_date(t, i).timestamp_ms) else float("nan"), 0),
        "getUTCMonth": (lambda t, a, i: float(_req_date(t, i)._dt_utc().month - 1) if not math.isnan(_req_date(t, i).timestamp_ms) else float("nan"), 0),
        "getUTCDate": (lambda t, a, i: float(_req_date(t, i)._dt_utc().day) if not math.isnan(_req_date(t, i).timestamp_ms) else float("nan"), 0),
        "toISOString": (to_iso, 0),
        "toJSON": (to_iso, 0),
        "toString": (to_str, 0),
    }
    for name, (fn, length) in methods.items():
        date_proto.define_own_property_value(name, JSNativeFunction(name, fn, length, fn_proto), enumerable=False)

    def date_construct(a: List[Any], i: Any, nt: Any) -> JSDate:
        if not a:
            ts = time.time() * 1000.0
        elif len(a) == 1:
            arg = a[0]
            if isinstance(arg, JSDate):
                ts = arg.timestamp_ms
            elif is_string(arg):
                ts = _parse_date_str(arg)
            else:
                ts = to_number(arg, i)
        else:
            yr = int(to_number(a[0], i))
            if 0 <= yr <= 99:
                yr += 1900
            mo = int(to_number(a[1], i)) + 1
            dy = int(to_number(a[2], i)) if len(a) > 2 else 1
            hr = int(to_number(a[3], i)) if len(a) > 3 else 0
            mn = int(to_number(a[4], i)) if len(a) > 4 else 0
            sc = int(to_number(a[5], i)) if len(a) > 5 else 0
            ms = int(to_number(a[6], i)) if len(a) > 6 else 0
            dt = datetime.datetime(yr, mo, dy, hr, mn, sc, ms * 1000)
            ts = dt.timestamp() * 1000.0
        return JSDate(ts, prototype=date_proto)

    def date_call(t: Any, a: List[Any], i: Any) -> str:
        return to_str(date_construct([], i, None), [], i)

    date_ctor = JSNativeFunction("Date", date_call, 7, fn_proto, is_constructor=True, construct_fn=date_construct)
    date_ctor.define_own_property_value("prototype", date_proto, writable=False, enumerable=False, configurable=False)
    date_proto.define_own_property_value("constructor", date_ctor, enumerable=False)
    date_ctor.define_own_property_value("now", JSNativeFunction("now", lambda t, a, i: time.time() * 1000.0, 0, fn_proto), enumerable=False)
    date_ctor.define_own_property_value("parse", JSNativeFunction("parse", lambda t, a, i: _parse_date_str(to_string(a[0] if a else UNDEFINED, i)), 1, fn_proto), enumerable=False)

    interp.global_object.define_own_property_value("Date", date_ctor, enumerable=False)
