"""Built-in String constructor and String.prototype methods."""

from __future__ import annotations

import re
from typing import Any, List

from ..conversions import is_callable, to_number, to_string
from ..errors import make_js_error
from ..functions import JSNativeFunction
from ..objects import JSArray, JSObject
from ..values import (
    NULL,
    SYM_ITERATOR,
    UNDEFINED,
    from_utf16_units,
    is_undefined,
    py_idx_to_utf16_idx,
    to_utf16_units,
    utf16_char_code_at,
    utf16_code_point_at,
    utf16_idx_to_py_idx,
    utf16_len,
    utf16_slice,
    utf16_unit_at,
)


def _make_str_iterator(s: str, interp: Any) -> JSObject:
    idx = 0
    it = JSObject(prototype=interp.object_prototype)

    def next_fn(t: Any, a: List[Any], i: Any) -> JSObject:
        nonlocal idx
        res = JSObject(prototype=i.object_prototype)
        if idx >= len(s):
            res.define_own_property_value("value", UNDEFINED)
            res.define_own_property_value("done", True)
            return res
        res.define_own_property_value("value", s[idx])
        res.define_own_property_value("done", False)
        idx += 1
        return res

    it.define_own_property_value("next", JSNativeFunction("next", next_fn, 0, interp.function_prototype), enumerable=False)
    it.define_own_property_value(SYM_ITERATOR, JSNativeFunction("[Symbol.iterator]", lambda t, a, i: t, 0, interp.function_prototype), enumerable=False)
    return it


def install_string_builtins(interp: Any) -> None:
    str_proto = interp.string_prototype
    fn_proto = interp.function_prototype

    def _s(t: Any, i: Any) -> str:
        if isinstance(t, str):
            return t
        if isinstance(t, JSObject) and hasattr(t, "_primitive_value") and isinstance(t._primitive_value, str):
            return t._primitive_value
        return to_string(t, i)

    def char_at(t: Any, a: List[Any], i: Any) -> str:
        s = _s(t, i)
        n_val = to_number(a[0] if a else 0, i)
        idx = 0 if n_val != n_val else int(n_val)
        u = utf16_unit_at(s, idx)
        return u if u is not None else ""

    def char_code_at(t: Any, a: List[Any], i: Any) -> float:
        s = _s(t, i)
        n_val = to_number(a[0] if a else 0, i)
        idx = 0 if n_val != n_val else int(n_val)
        return utf16_char_code_at(s, idx)

    def code_point_at(t: Any, a: List[Any], i: Any) -> Any:
        s = _s(t, i)
        n_val = to_number(a[0] if a else 0, i)
        idx = 0 if n_val != n_val else int(n_val)
        return utf16_code_point_at(s, idx)

    def slice_fn(t: Any, a: List[Any], i: Any) -> str:
        s = _s(t, i)
        n = utf16_len(s)
        start = int(to_number(a[0], i)) if a and not is_undefined(a[0]) else 0
        end = int(to_number(a[1], i)) if len(a) > 1 and not is_undefined(a[1]) else n
        if start < 0:
            start = max(n + start, 0)
        if end < 0:
            end = max(n + end, 0)
        return utf16_slice(s, start, end)

    def substring_fn(t: Any, a: List[Any], i: Any) -> str:
        s = _s(t, i)
        n = utf16_len(s)
        start = max(0, min(n, int(to_number(a[0], i)))) if a and not is_undefined(a[0]) else 0
        end = max(0, min(n, int(to_number(a[1], i)))) if len(a) > 1 and not is_undefined(a[1]) else n
        if start > end:
            start, end = end, start
        return utf16_slice(s, start, end)

    def index_of_fn(t: Any, a: List[Any], i: Any) -> float:
        s = _s(t, i)
        sub = to_string(a[0] if a else UNDEFINED, i)
        pos_u16 = max(0, int(to_number(a[1], i))) if len(a) > 1 and not is_undefined(a[1]) else 0
        py_pos = utf16_idx_to_py_idx(s, pos_u16)
        found = s.find(sub, py_pos)
        return float(py_idx_to_utf16_idx(s, found)) if found != -1 else -1.0

    def last_index_of_fn(t: Any, a: List[Any], i: Any) -> float:
        s = _s(t, i)
        sub = to_string(a[0] if a else UNDEFINED, i)
        if len(a) > 1 and not is_undefined(a[1]):
            n_val = to_number(a[1], i)
            pos_u16 = utf16_len(s) if n_val != n_val else max(0, int(n_val))
            py_end = utf16_idx_to_py_idx(s, pos_u16 + utf16_len(sub))
            found = s.rfind(sub, 0, py_end)
        else:
            found = s.rfind(sub)
        return float(py_idx_to_utf16_idx(s, found)) if found != -1 else -1.0

    def at_fn(t: Any, a: List[Any], i: Any) -> Any:
        s = _s(t, i)
        units = to_utf16_units(s)
        idx = int(to_number(a[0] if a else 0, i))
        if idx < 0:
            idx += len(units)
        return units[idx] if 0 <= idx < len(units) else UNDEFINED

    def split_fn(t: Any, a: List[Any], i: Any) -> JSArray:
        s = _s(t, i)
        if not a or is_undefined(a[0]):
            return JSArray([s], prototype=i.array_prototype)
        sep = a[0]
        limit = int(to_number(a[1], i)) if len(a) > 1 and not is_undefined(a[1]) else None
        if hasattr(sep, "_pattern"):
            parts = sep._run("split", s, interpreter=i)
        else:
            sep_s = to_string(sep, i)
            parts = list(s) if sep_s == "" else s.split(sep_s)
        if limit is not None:
            parts = parts[: max(0, limit)]
        return JSArray(parts, prototype=i.array_prototype)

    def replace_fn(t: Any, a: List[Any], i: Any, replace_all: bool = False) -> str:
        s = _s(t, i)
        search = a[0] if a else UNDEFINED
        rep = a[1] if len(a) > 1 else UNDEFINED
        if hasattr(search, "_pattern"):
            is_global = "g" in search._flags or replace_all
            count = 0 if is_global else 1
            if is_callable(rep):
                def cb(m: re.Match[str]) -> str:
                    args: List[Any] = [m.group(0)] + [g if g is not None else UNDEFINED for g in m.groups()] + [float(m.start()), s]
                    if m.groupdict():
                        gobj = JSObject(prototype=NULL)
                        for gk, gv in m.groupdict().items():
                            gobj.define_own_property_value(gk, gv if gv is not None else UNDEFINED)
                        args.append(gobj)
                    return to_string(rep.call(UNDEFINED, args, i), i)
                return search._run("sub", cb, s, count=count, interpreter=i)
            rep_str = to_string(rep, i)
            def _js_rep(m: re.Match[str]) -> str:
                out_parts: List[str] = []
                idx = 0
                while idx < len(rep_str):
                    if rep_str[idx] == "$" and idx + 1 < len(rep_str):
                        nxt = rep_str[idx + 1]
                        if nxt == "$":
                            out_parts.append("$")
                            idx += 2
                            continue
                        if nxt == "&":
                            out_parts.append(m.group(0))
                            idx += 2
                            continue
                        if nxt == "`":
                            out_parts.append(s[: m.start()])
                            idx += 2
                            continue
                        if nxt == "'":
                            out_parts.append(s[m.end() :])
                            idx += 2
                            continue
                        if nxt.isdigit():
                            num_str = nxt
                            if idx + 2 < len(rep_str) and rep_str[idx + 2].isdigit():
                                two = int(rep_str[idx + 1 : idx + 3])
                                if 1 <= two <= len(m.groups()):
                                    num_str = rep_str[idx + 1 : idx + 3]
                            g_idx = int(num_str)
                            if 1 <= g_idx <= len(m.groups()):
                                out_parts.append(m.group(g_idx) or "")
                                idx += 1 + len(num_str)
                                continue
                        if nxt == "<" and m.groupdict():
                            end_gt = rep_str.find(">", idx + 2)
                            if end_gt != -1:
                                gname = rep_str[idx + 2 : end_gt]
                                out_parts.append(m.groupdict().get(gname) or "")
                                idx = end_gt + 1
                                continue
                    out_parts.append(rep_str[idx])
                    idx += 1
                return "".join(out_parts)
            return search._run("sub", _js_rep, s, count=count, interpreter=i)
        search_s = to_string(search, i)
        if is_callable(rep):
            if replace_all:
                out = []
                start = 0
                while True:
                    idx = s.find(search_s, start)
                    if idx == -1:
                        out.append(s[start:])
                        break
                    out.append(s[start:idx])
                    out.append(to_string(rep.call(UNDEFINED, [search_s, float(idx), s], i), i))
                    start = idx + max(1, len(search_s))
                return "".join(out)
            idx = s.find(search_s)
            if idx == -1:
                return s
            rep_s = to_string(rep.call(UNDEFINED, [search_s, float(idx), s], i), i)
            return s[:idx] + rep_s + s[idx + len(search_s) :]
        rep_s = to_string(rep, i)
        def _expand_str_rep(pos: int) -> str:
            if "$" not in rep_s:
                return rep_s
            out_p: List[str] = []
            k = 0
            while k < len(rep_s):
                if rep_s[k] == "$" and k + 1 < len(rep_s):
                    nx = rep_s[k + 1]
                    if nx == "$":
                        out_p.append("$"); k += 2; continue
                    if nx == "&":
                        out_p.append(search_s); k += 2; continue
                    if nx == "`":
                        out_p.append(s[:pos]); k += 2; continue
                    if nx == "'":
                        out_p.append(s[pos + len(search_s):]); k += 2; continue
                out_p.append(rep_s[k]); k += 1
            return "".join(out_p)
        if replace_all:
            if search_s == "":
                parts = [_expand_str_rep(0)]
                for p_idx, ch_s in enumerate(s):
                    parts.append(ch_s)
                    parts.append(_expand_str_rep(p_idx + 1))
                return "".join(parts)
            out_all: List[str] = []
            st_idx = 0
            while True:
                f_idx = s.find(search_s, st_idx)
                if f_idx == -1:
                    out_all.append(s[st_idx:])
                    break
                out_all.append(s[st_idx:f_idx])
                out_all.append(_expand_str_rep(f_idx))
                st_idx = f_idx + len(search_s)
            return "".join(out_all)
        f_idx = s.find(search_s)
        if f_idx == -1:
            return s
        return s[:f_idx] + _expand_str_rep(f_idx) + s[f_idx + len(search_s):]

    def match_fn(t: Any, a: List[Any], i: Any) -> Any:
        s = _s(t, i)
        arg = a[0] if a else UNDEFINED
        if hasattr(arg, "_pattern"):
            if "g" in arg._flags:
                matches = [m.group(0) for m in arg.iter_matches(s, i)]
                return JSArray(matches, prototype=i.array_prototype) if matches else NULL
            return arg.exec_str(s, i)
        m = re.search(re.escape(to_string(arg, i)), s)
        if not m:
            return NULL
        arr = JSArray([m.group(0)], prototype=i.array_prototype)
        arr.define_own_property_value("index", float(m.start()))
        arr.define_own_property_value("input", s)
        return arr

    def match_all_fn(t: Any, a: List[Any], i: Any) -> JSArray:
        s = _s(t, i)
        arg = a[0] if a else UNDEFINED
        if hasattr(arg, "_pattern"):
            if "g" not in arg._flags:
                raise make_js_error("TypeError", "String.prototype.matchAll called with a non-global RegExp argument", i)
            re_obj = arg
        else:
            from .regexp_builtin import JSRegExp
            pat = "" if is_undefined(arg) else re.escape(to_string(arg, i))
            re_obj = JSRegExp(pat, "g", prototype=i.regexp_prototype)
        results: List[Any] = []
        for m in re_obj.iter_matches(s, i):
            groups = [m.group(0)] + [g if g is not None else UNDEFINED for g in m.groups()]
            arr = JSArray(groups, prototype=i.array_prototype)
            arr.define_own_property_value("index", float(py_idx_to_utf16_idx(s, m.start())))
            arr.define_own_property_value("input", s)
            if re_obj._compiled.groupindex:
                gobj = JSObject(prototype=NULL)
                for gk, gv in m.groupdict().items():
                    gobj.define_own_property_value(gk, gv if gv is not None else UNDEFINED)
                arr.define_own_property_value("groups", gobj)
            else:
                arr.define_own_property_value("groups", UNDEFINED)
            results.append(arr)
        return JSArray(results, prototype=i.array_prototype)

    def search_fn(t: Any, a: List[Any], i: Any) -> float:
        s = _s(t, i)
        arg = a[0] if a else UNDEFINED
        if hasattr(arg, "_pattern"):
            m = arg._run("search", s, interpreter=i)
            return float(py_idx_to_utf16_idx(s, m.start())) if m else -1.0
        idx_f = s.find(to_string(arg, i)); return float(py_idx_to_utf16_idx(s, idx_f)) if idx_f != -1 else -1.0

    methods = {
        "charAt": (char_at, 1),
        "charCodeAt": (char_code_at, 1),
        "codePointAt": (code_point_at, 1),
        "indexOf": (index_of_fn, 1),
        "lastIndexOf": (last_index_of_fn, 1),
        "includes": (lambda t, a, i: to_string(a[0] if a else UNDEFINED, i) in _s(t, i)[max(0, int(to_number(a[1], i)) if len(a) > 1 else 0):], 1),
        "startsWith": (lambda t, a, i: _s(t, i).startswith(to_string(a[0] if a else UNDEFINED, i), max(0, int(to_number(a[1], i)) if len(a) > 1 else 0)), 1),
        "endsWith": (lambda t, a, i: _s(t, i)[: int(to_number(a[1], i)) if len(a) > 1 and not is_undefined(a[1]) else len(_s(t, i))].endswith(to_string(a[0] if a else UNDEFINED, i)), 1),
        "slice": (slice_fn, 2),
        "substring": (substring_fn, 2),
        "split": (split_fn, 2),
        "trim": (lambda t, a, i: _s(t, i).strip(), 0),
        "trimStart": (lambda t, a, i: _s(t, i).lstrip(), 0),
        "trimEnd": (lambda t, a, i: _s(t, i).rstrip(), 0),
        "toUpperCase": (lambda t, a, i: _s(t, i).upper(), 0),
        "toLowerCase": (lambda t, a, i: _s(t, i).lower(), 0),
        "replace": (lambda t, a, i: replace_fn(t, a, i, False), 2),
        "replaceAll": (lambda t, a, i: replace_fn(t, a, i, True), 2),
        "match": (match_fn, 1),
        "matchAll": (match_all_fn, 1),
        "search": (search_fn, 1),
        "padStart": (lambda t, a, i: _s(t, i).rjust(int(to_number(a[0], i)), (to_string(a[1], i) or " ")[0]) if a and len(a) > 1 and not is_undefined(a[1]) else _s(t, i).rjust(int(to_number(a[0], i)) if a else 0), 1),
        "padEnd": (lambda t, a, i: _s(t, i).ljust(int(to_number(a[0], i)), (to_string(a[1], i) or " ")[0]) if a and len(a) > 1 and not is_undefined(a[1]) else _s(t, i).ljust(int(to_number(a[0], i)) if a else 0), 1),
        "repeat": (lambda t, a, i: _s(t, i) * max(0, int(to_number(a[0] if a else 0, i))), 1),
        "concat": (lambda t, a, i: _s(t, i) + "".join(to_string(x, i) for x in a), 1),
        "at": (at_fn, 1),
        "toString": (lambda t, a, i: _s(t, i), 0),
        "valueOf": (lambda t, a, i: _s(t, i), 0),
    }
    for name, (fn, length) in methods.items():
        str_proto.define_own_property_value(name, JSNativeFunction(name, fn, length, fn_proto), enumerable=False)

    str_proto.define_own_property_value(
        SYM_ITERATOR,
        JSNativeFunction("[Symbol.iterator]", lambda t, a, i: _make_str_iterator(_s(t, i), i), 0, fn_proto),
        enumerable=False,
    )

    def str_call(t: Any, a: List[Any], i: Any) -> str:
        return "" if not a else to_string(a[0], i)

    def str_construct(a: List[Any], i: Any, nt: Any) -> JSObject:
        val = str_call(None, a, i)
        obj = JSObject(prototype=str_proto)
        obj._primitive_value = val  # type: ignore[attr-defined]
        units = to_utf16_units(val)
        obj.define_own_property_value("length", float(len(units)), writable=False, enumerable=False, configurable=False)
        for u_idx, u_ch in enumerate(units):
            obj.define_own_property_value(str(u_idx), u_ch, writable=False, enumerable=True, configurable=False)
        return obj

    def from_code_point(t: Any, a: List[Any], i: Any) -> str:
        out_cp: List[str] = []
        for c in a:
            n_val = to_number(c, i)
            if n_val != n_val or n_val < 0 or n_val > 0x10FFFF or n_val != int(n_val):
                raise make_js_error("RangeError", f"Invalid code point {n_val}", i)
            out_cp.append(chr(int(n_val)))
        return "".join(out_cp)

    str_ctor = JSNativeFunction("String", str_call, 1, fn_proto, is_constructor=True, construct_fn=str_construct)
    str_ctor.define_own_property_value("prototype", str_proto, writable=False, enumerable=False, configurable=False)
    str_proto.define_own_property_value("constructor", str_ctor, enumerable=False)
    str_ctor.define_own_property_value("fromCharCode", JSNativeFunction("fromCharCode", lambda t, a, i: from_utf16_units([chr(int(to_number(c, i)) & 0xFFFF) for c in a]), 1, fn_proto), enumerable=False)
    str_ctor.define_own_property_value("fromCodePoint", JSNativeFunction("fromCodePoint", from_code_point, 1, fn_proto), enumerable=False)

    interp.global_object.define_own_property_value("String", str_ctor, enumerable=False)
