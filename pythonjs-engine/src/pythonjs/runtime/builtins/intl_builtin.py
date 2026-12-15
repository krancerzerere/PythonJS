"""Small ECMAScript Intl API subset backed by Python locale-independent formatting."""

from __future__ import annotations

import datetime
import math
from typing import Any, List, Optional

from ..conversions import to_number, to_string
from ..errors import make_js_error
from ..functions import JSNativeFunction
from ..objects import JSObject
from ..values import UNDEFINED, is_string
from .date_builtin import JSDate


def _locale(locales: Any) -> str:
    if isinstance(locales, JSObject):
        locales = locales.get("0", None)
    if is_string(locales):
        if locales.startswith("en"):
            return "en-US"
        if locales.startswith("de"):
            return "de-DE"
    return "en-US"


def install_intl_builtins(interp: Any) -> None:
    g = interp.global_object
    obj_proto = interp.object_prototype
    fn_proto = interp.function_prototype

    intl_obj = JSObject(prototype=obj_proto)

    # NumberFormat
    nf_proto = JSObject(prototype=obj_proto)

    def nf_ctor(t: Any, a: List[Any], i: Any) -> JSObject:
        locales = a[0] if a else UNDEFINED
        options = a[1] if len(a) > 1 else UNDEFINED
        locale = _locale(locales)
        style = "decimal"
        currency = "USD"
        minimum_fraction = None
        maximum_fraction = None
        use_grouping = True
        if isinstance(options, JSObject):
            style_val = options.get("style", i)
            if is_string(style_val):
                style = style_val
            currency_val = options.get("currency", i)
            if is_string(currency_val):
                currency = currency_val.upper()
            grouping_val = options.get("useGrouping", i)
            if grouping_val is False:
                use_grouping = False
            minimum_val = options.get("minimumFractionDigits", i)
            maximum_val = options.get("maximumFractionDigits", i)
            if isinstance(minimum_val, (int, float)):
                minimum_fraction = max(0, min(20, int(minimum_val)))
            if isinstance(maximum_val, (int, float)):
                maximum_fraction = max(0, min(20, int(maximum_val)))
        if maximum_fraction is None:
            maximum_fraction = 0 if style == "currency" and currency == "JPY" else (2 if style in ("currency", "percent") else 3)
        if minimum_fraction is None:
            minimum_fraction = 2 if style == "currency" else (0 if style == "decimal" else 0)
        if minimum_fraction > maximum_fraction:
            minimum_fraction = maximum_fraction
        nf = JSObject(prototype=nf_proto)
        nf._intl_locale = locale
        nf._intl_style = style
        nf._intl_currency = currency
        nf._intl_minimum_fraction = minimum_fraction
        nf._intl_maximum_fraction = maximum_fraction
        nf._intl_use_grouping = use_grouping
        return nf

    def nf_format(t: Any, a: List[Any], i: Any) -> str:
        if not isinstance(t, JSObject):
            raise make_js_error("TypeError", "Intl.NumberFormat.prototype.format called on incompatible receiver", i)
        value = to_number(a[0] if a else UNDEFINED, i)
        if math.isnan(value):
            return "NaN"
        if math.isinf(value):
            return "Infinity" if value > 0 else "-Infinity"
        style = getattr(t, "_intl_style", "decimal")
        maximum_fraction = getattr(t, "_intl_maximum_fraction", 3)
        minimum_fraction = getattr(t, "_intl_minimum_fraction", 0)
        if style == "percent":
            value *= 100.0
        text = f"{value:,.{maximum_fraction}f}" if getattr(t, "_intl_use_grouping", True) else f"{value:.{maximum_fraction}f}"
        if "." in text:
            whole, fraction = text.rsplit(".", 1)
            fraction = fraction.rstrip("0")
            if len(fraction) < minimum_fraction:
                fraction = fraction.ljust(minimum_fraction, "0")
            text = whole if not fraction else whole + "." + fraction
        elif minimum_fraction > 0:
            text += "." + ("0" * minimum_fraction)
        if getattr(t, "_intl_locale", "en-US").startswith("de"):
            text = text.replace(",", "X").replace(".", ",").replace("X", ".")
        if style == "percent":
            text += "%"
        elif style == "currency":
            symbols = {"USD": "$", "EUR": "€", "GBP": "£", "JPY": "¥"}
            symbol = symbols.get(getattr(t, "_intl_currency", "USD"), getattr(t, "_intl_currency", "USD"))
            text = symbol + text
        return text

    nf_proto.define_own_property_value("format", JSNativeFunction("format", nf_format, 1, fn_proto), enumerable=False)
    nf_proto.define_own_property_value("resolvedOptions", JSNativeFunction("resolvedOptions", lambda t, a, i: _resolved_number_format(t), 0, fn_proto), enumerable=False)

    def _resolved_number_format(t: JSObject) -> JSObject:
        options = JSObject(prototype=interp.object_prototype)
        options.set("locale", getattr(t, "_intl_locale", "en-US"))
        options.set("style", getattr(t, "_intl_style", "decimal"))
        options.set("currency", getattr(t, "_intl_currency", "USD"))
        options.set("minimumFractionDigits", float(getattr(t, "_intl_minimum_fraction", 0)))
        options.set("maximumFractionDigits", float(getattr(t, "_intl_maximum_fraction", 3)))
        options.set("useGrouping", getattr(t, "_intl_use_grouping", True))
        return options

    nf_ctor = JSNativeFunction("NumberFormat", nf_ctor, 2, fn_proto, is_constructor=True)
    nf_ctor.define_own_property_value("prototype", nf_proto, writable=False, enumerable=False, configurable=False)
    nf_proto.define_own_property_value("constructor", nf_ctor, enumerable=False)

    # Collator
    collator_proto = JSObject(prototype=obj_proto)

    def collator_ctor(t: Any, a: List[Any], i: Any) -> JSObject:
        collator = JSObject(prototype=collator_proto)
        collator._intl_locale = _locale(a[0] if a else UNDEFINED)
        return collator

    collator_proto.define_own_property_value(
        "compare",
        JSNativeFunction("compare", lambda t, a, i: (lambda x, y: -1.0 if x < y else (1.0 if x > y else 0.0))(to_string(a[0] if a else "", i).lower(), to_string(a[1] if len(a) > 1 else "", i).lower()), 2, fn_proto),
        enumerable=False,
    )
    collator_proto.define_own_property_value("resolvedOptions", JSNativeFunction("resolvedOptions", lambda t, a, i: _resolved_collator(t), 0, fn_proto), enumerable=False)

    def _resolved_collator(t: JSObject) -> JSObject:
        options = JSObject(prototype=interp.object_prototype)
        options.set("locale", getattr(t, "_intl_locale", "en-US"))
        options.set("usage", "sort")
        options.set("sensitivity", "variant")
        return options

    collator_ctor_fn = JSNativeFunction("Collator", collator_ctor, 2, fn_proto, is_constructor=True)
    collator_ctor_fn.define_own_property_value("prototype", collator_proto, writable=False, enumerable=False, configurable=False)
    collator_proto.define_own_property_value("constructor", collator_ctor_fn, enumerable=False)

    # DateTimeFormat
    dtf_proto = JSObject(prototype=obj_proto)

    def dtf_ctor(t: Any, a: List[Any], i: Any) -> JSObject:
        dtf = JSObject(prototype=dtf_proto)
        dtf._intl_locale = _locale(a[0] if a else UNDEFINED)
        dtf._intl_options = a[1] if len(a) > 1 else UNDEFINED
        return dtf

    def dtf_format(t: Any, a: List[Any], i: Any) -> str:
        value = a[0] if a else UNDEFINED
        if isinstance(value, JSDate):
            timestamp = value.timestamp_ms
        else:
            timestamp = to_number(value, i)
        if math.isnan(timestamp) or math.isinf(timestamp):
            raise make_js_error("RangeError", "Invalid time value", i)
        dt = datetime.datetime.fromtimestamp(timestamp / 1000.0, tz=datetime.timezone.utc)
        options = getattr(t, "_intl_options", UNDEFINED)
        year = options.get("year", i) if isinstance(options, JSObject) else UNDEFINED
        month = options.get("month", i) if isinstance(options, JSObject) else UNDEFINED
        day = options.get("day", i) if isinstance(options, JSObject) else UNDEFINED
        hour = options.get("hour", i) if isinstance(options, JSObject) else UNDEFINED
        minute = options.get("minute", i) if isinstance(options, JSObject) else UNDEFINED
        second = options.get("second", i) if isinstance(options, JSObject) else UNDEFINED
        parts: List[str] = []
        if is_string(year) or isinstance(year, str):
            parts.append(str(dt.year).zfill(4))
        if is_string(month) or isinstance(month, str):
            month_num = dt.month
            month_text = str(month_num).zfill(2) if month == "2-digit" else str(month_num)
            parts.append(month_text)
        if is_string(day) or isinstance(day, str):
            parts.append(str(dt.day).zfill(2) if day == "2-digit" else str(dt.day))
        date_text = "/".join(parts) if parts else dt.strftime("%Y-%m-%d")
        time_parts: List[str] = []
        if is_string(hour) or isinstance(hour, str):
            time_parts.append(str(dt.hour).zfill(2) if hour == "2-digit" else str(dt.hour))
        if is_string(minute) or isinstance(minute, str):
            time_parts.append(str(dt.minute).zfill(2) if minute == "2-digit" else str(dt.minute))
        if is_string(second) or isinstance(second, str):
            time_parts.append(str(dt.second).zfill(2) if second == "2-digit" else str(dt.second))
        time_text = ":".join(time_parts)
        return (date_text + (" " + time_text if time_text else "")).strip()

    dtf_proto.define_own_property_value("format", JSNativeFunction("format", dtf_format, 1, fn_proto), enumerable=False)
    dtf_proto.define_own_property_value("resolvedOptions", JSNativeFunction("resolvedOptions", lambda t, a, i: _resolved_dtf(t), 0, fn_proto), enumerable=False)

    def _resolved_dtf(t: JSObject) -> JSObject:
        options = JSObject(prototype=interp.object_prototype)
        options.set("locale", getattr(t, "_intl_locale", "en-US"))
        return options

    dtf_ctor_fn = JSNativeFunction("DateTimeFormat", dtf_ctor, 2, fn_proto, is_constructor=True)
    dtf_ctor_fn.define_own_property_value("prototype", dtf_proto, writable=False, enumerable=False, configurable=False)
    dtf_proto.define_own_property_value("constructor", dtf_ctor_fn, enumerable=False)

    intl_obj.define_own_property_value("NumberFormat", nf_ctor, enumerable=False)
    intl_obj.define_own_property_value("Collator", collator_ctor_fn, enumerable=False)
    intl_obj.define_own_property_value("DateTimeFormat", dtf_ctor_fn, enumerable=False)
    g.define_own_property_value("Intl", intl_obj, enumerable=False)
