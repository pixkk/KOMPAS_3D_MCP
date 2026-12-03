"""Core COM layer for the KOMPAS-3D MCP server.

* one dedicated STA worker thread for every COM call
* handle registry (COM objects are referenced from MCP by string handles "h12")
* automatic QueryInterface cast when a member is missing on the current interface
* enum / constant resolution from the KOMPAS type libraries
"""
from __future__ import annotations

import json
import os
import threading
from concurrent.futures import ThreadPoolExecutor

import pythoncom
import pywintypes
import win32com.client as wc
from win32com.client import gencache

from .locate import kompas_bin  # noqa: E402  (KOMPAS Bin folder is resolved lazily, see locate.py)
CATALOG_PATH = os.path.join(os.path.dirname(os.path.abspath(__file__)), "api_catalog.json")


# --------------------------------------------------------------------------- threading
def _init_com():
    pythoncom.CoInitialize()


EXECUTOR = ThreadPoolExecutor(max_workers=1, thread_name_prefix="kompas-com", initializer=_init_com)


def run_com(fn, *a, **kw):
    """Run fn in the COM thread and wait."""
    return EXECUTOR.submit(fn, *a, **kw).result()


# --------------------------------------------------------------------------- catalog / enums
_CATALOG = None
_ENUM_BY = None  # enum name -> {member: value}
_ENUM_FLAT = None  # member -> value


def catalog() -> dict:
    global _CATALOG
    if _CATALOG is None:
        with open(CATALOG_PATH, encoding="utf-8") as f:
            _CATALOG = json.load(f)
    return _CATALOG


def _build_enums():
    global _ENUM_BY, _ENUM_FLAT
    if _ENUM_BY is not None:
        return
    by, flat = {}, {}
    for lib, items in catalog().items():
        for name, e in items.items():
            if e["kind"] == "enum":
                by.setdefault(name, {}).update(e["values"])
                for k, v in e["values"].items():
                    flat.setdefault(k, v)
    _ENUM_BY, _ENUM_FLAT = by, flat


def enum_value(spec):
    """'EnumName.member' | 'member' | int -> int"""
    if isinstance(spec, (int, float)):
        return int(spec)
    _build_enums()
    s = str(spec).lstrip("#")
    if "." in s:
        en, mem = s.split(".", 1)
        if en in _ENUM_BY and mem in _ENUM_BY[en]:
            return _ENUM_BY[en][mem]
        raise KeyError(f"enum member not found: {s}")
    if s in _ENUM_FLAT:
        return _ENUM_FLAT[s]
    try:
        return int(s)
    except ValueError:
        raise KeyError(f"unknown enum member: {s}")


def enum_members(name: str):
    _build_enums()
    return _ENUM_BY.get(name)


def enum_search(query: str, limit: int = 40):
    _build_enums()
    q = query.lower()
    res = []
    for en, mem in _ENUM_BY.items():
        if q in en.lower():
            res.append({"enum": en, "values": mem})
        else:
            hit = {k: v for k, v in mem.items() if q in k.lower()}
            if hit:
                res.append({"enum": en, "values": hit})
        if len(res) >= limit:
            break
    return res


# --------------------------------------------------------------------------- application
class _State:
    app7 = None
    app5 = None
    m7 = None
    m5 = None
    m2d = None
    m3d = None
    sketch_doc = None  # IFragmentDocument being edited (3D sketch) -> 2D target
    sketch = None
    ready = False


S = _State()


def _ensure_module(tlb: str):
    tl = pythoncom.LoadTypeLib(os.path.join(kompas_bin(), tlb))
    at = tl.GetLibAttr()
    return gencache.EnsureModule(str(at[0]), at[1], at[3], at[4])


def connect(visible: bool = True, new_instance: bool = False):
    if S.m7 is None:
        S.m7 = _ensure_module("kAPI7.tlb")
    try:
        if new_instance:
            S.app7 = wc.DispatchEx("Kompas.Application.7")
        else:
            S.app7 = wc.Dispatch("Kompas.Application.7")
        S.app7 = S.m7.IApplication(S.app7)
    except pywintypes.com_error as e:
        raise RuntimeError(f"Cannot start KOMPAS-3D: {fmt_err(e)}")
    if visible:
        S.app7.Visible = True
    S.ready = True
    return S.app7


def app7():
    if S.app7 is None:
        connect()
    else:
        try:  # alive check
            S.app7.Visible
        except Exception:
            S.app7 = None
            connect()
    return S.app7


def app5():
    """Legacy API5 application object (ksApplication)."""
    if S.app5 is None:
        if S.m5 is None:
            S.m5 = _ensure_module("kAPI5.tlb")
        S.app5 = wc.Dispatch("Kompas.Application.5")
    return S.app5


def M7():
    app7()
    return S.m7


def cast(obj, iface: str):
    """QueryInterface to a kAPI7 interface by name."""
    M = M7()
    cls = getattr(M, iface, None)
    if cls is None:
        raise KeyError(f"unknown kAPI7 interface {iface}")
    return _strict(cls, obj, iface)


def _strict(cls, obj, iface):
    """gen_py silently keeps the original object when QueryInterface fails, which sends calls to wrong DISPIDs.
    Verify the interface is really supported."""
    try:
        d = obj._oleobj_.QueryInterface(pythoncom.MakeIID(str(cls.CLSID)), pythoncom.IID_IDispatch)
    except pythoncom.com_error:
        raise TypeError(f"{tname(obj)} does not support interface {iface}")
    return cls(d)


# --------------------------------------------------------------------------- errors
def fmt_err(e: Exception) -> str:
    if isinstance(e, pywintypes.com_error):
        ex = e.excepinfo
        if ex and len(ex) > 2 and ex[2]:
            return f"COM error 0x{e.hresult & 0xFFFFFFFF:08X}: {ex[2]}"
        return f"COM error 0x{e.hresult & 0xFFFFFFFF:08X}: {e.strerror}"
    return f"{type(e).__name__}: {e}"


# --------------------------------------------------------------------------- handles
class Handles:
    def __init__(self):
        self._d = {}
        self._n = 0
        self._lock = threading.Lock()

    def put(self, obj) -> str:
        with self._lock:
            self._n += 1
            hid = f"h{self._n}"
            self._d[hid] = obj
            return hid

    def get(self, hid: str):
        k = hid.lstrip("@")
        if k not in self._d:
            raise KeyError(f"unknown handle {hid} (released or never existed)")
        return self._d[k]

    def release(self, hid: str | None = None):
        with self._lock:
            if hid is None:
                n = len(self._d)
                self._d.clear()
                return n
            return 1 if self._d.pop(hid.lstrip("@"), None) is not None else 0

    def __len__(self):
        return len(self._d)


H = Handles()


def is_com(v) -> bool:
    return hasattr(v, "_oleobj_")


def tname(obj) -> str:
    n = type(obj).__name__
    return n if n not in ("CDispatch", "Dispatch") else "IDispatch"


def conv_out(v, depth=0):
    if v is None or isinstance(v, (bool, int, float, str)):
        return v
    if is_com(v):
        return {"handle": "@" + H.put(v), "type": tname(v)}
    if isinstance(v, (tuple, list)):
        return [conv_out(x, depth + 1) for x in v]
    if isinstance(v, pywintypes.TimeType):
        return str(v)
    if isinstance(v, (bytes, bytearray)):
        return v.hex()
    return str(v)


def conv_in(v):
    if isinstance(v, str):
        if v.startswith("@"):
            return H.get(v)
        if v.startswith("#"):
            return enum_value(v)
        return v
    if isinstance(v, dict):
        if "handle" in v:
            return H.get(v["handle"])
        if "enum" in v:
            return enum_value(v["enum"])
        return v
    if isinstance(v, (list, tuple)):
        return tuple(conv_in(x) for x in v)
    return v


def obj_of(ref):
    """Accepts '@h3', {'handle':'@h3'} or a raw COM object."""
    if is_com(ref):
        return ref
    if isinstance(ref, dict):
        ref = ref.get("handle")
    return H.get(ref)


# --------------------------------------------------------------------------- generic member access with auto-cast
_cast_cache: dict = {}


def _candidates(member: str):
    cat = catalog()["kAPI7"]
    out = []
    for n, e in cat.items():
        if e["kind"] in ("interface", "dispatch") and n.startswith("I"):
            for m in e["members"]:
                if m[0] == member:
                    out.append(n)
                    break
    return out


def resolve(obj, member: str):
    """Return (obj_with_member, value-getter-target). Tries QueryInterface casts if the member is missing."""
    if hasattr(obj, member) or member.startswith("_"):
        return obj
    key = (tname(obj), member)
    if key in _cast_cache:
        try:
            return _strict(getattr(S.m7, _cast_cache[key]), obj, _cast_cache[key])
        except Exception:
            pass
    M = M7()
    for cand in _candidates(member):
        cls = getattr(M, cand, None)
        if cls is None:
            continue
        try:
            o2 = _strict(cls, obj, cand)
            if hasattr(o2, member):
                _cast_cache[key] = cand
                return o2
        except Exception:
            continue
    raise AttributeError(f"{tname(obj)} has no member '{member}' (no castable interface found)")


def get_member(obj, member: str, args=None):
    o = resolve(obj, member)
    v = getattr(o, member)
    if callable(v) and not is_com(v):
        return v(*[conv_in(a) for a in (args or [])])
    if args and is_com(v):  # default-property collection access e.g. Item(1)
        return v(*[conv_in(a) for a in args])
    return v


def set_member(obj, member: str, value, args=None):
    """Set a property. Indexed properties (e.g. IRotated.Angle(Normal)) are exposed by pywin32 as Set<Name>(args..., value)."""
    o = resolve(obj, member)
    if args:
        getattr(o, "Set" + member)(*[conv_in(a) for a in args], conv_in(value))
    else:
        setattr(o, member, conv_in(value))


def call_member(obj, member: str, args=None):
    o = resolve(obj, member)
    f = getattr(o, member)
    if not callable(f):
        raise TypeError(f"{member} is a property, use kompas_get")
    return f(*[conv_in(a) for a in (args or [])])


# --------------------------------------------------------------------------- document helpers
def active_doc():
    d = app7().ActiveDocument
    if d is None:
        raise RuntimeError("No active document in KOMPAS-3D")
    return d


def doc_type(d) -> int:
    return int(d.DocumentType)


def doc2d(d=None):
    """Current 2D target: a sketch being edited, else the active drawing/fragment."""
    if d is None:
        if S.sketch_doc is not None:
            return cast(S.sketch_doc, "IKompasDocument2D")
        d = active_doc()
    t = doc_type(d)
    if t not in (1, 2):
        raise RuntimeError(
            f"Active document type {t} is not a drawing/fragment (use sketch_begin to draw in a 3D sketch)")
    return cast(d, "IKompasDocument2D")


def doc3d(d=None):
    d = d or active_doc()
    if doc_type(d) not in (4, 5):
        raise RuntimeError("Active document is not a 3D part/assembly")
    return cast(d, "IKompasDocument3D")


def find_view(d2, view=None):
    views = d2.ViewsAndLayersManager.Views
    if view is None:
        return views.ActiveView
    if isinstance(view, str) and view.startswith("@"):
        return cast(H.get(view), "IView")
    v = views.ViewByNumber(int(view))
    if v is None:
        raise KeyError(f"view number {view} not found")
    return v


def dc(view=None):
    """IDrawingContainer of a view (default: current)."""
    return cast(find_view(doc2d(), view), "IDrawingContainer")


def sc(view=None):
    return cast(find_view(doc2d(), view), "ISymbols2DContainer")


def apply(obj, props: dict | None):
    for k, v in (props or {}).items():
        set_member(obj, k, v)
    return obj


def done(obj):
    """Update() a drawing object and return a handle dict."""
    ok = None
    try:
        ok = obj.Update()
    except Exception:
        pass
    r = conv_out(obj)
    r["iface"] = r.pop("type")
    if ok is False:
        r["update"] = False
    return r


def supported_interfaces(obj):
    """Names of all kAPI7 interfaces the COM object answers QueryInterface for."""
    M = M7()
    res = []
    for n in dir(M):
        if n.startswith("I"):
            cls = getattr(M, n)
            iid = getattr(cls, "CLSID", None)
            if iid is None:
                continue
            try:
                obj._oleobj_.QueryInterface(pythoncom.MakeIID(str(iid)), pythoncom.IID_IDispatch)
                res.append(n)
            except Exception:
                pass
    return res


def kompas_error(clear: bool = True):
    """Last error reported by KOMPAS itself (IApplication.KompasError): {'code','description'} or None."""
    try:
        e = app7().KompasError
        code = int(e.Code)
        if not code:
            return None
        res = {"code": code, "description": e.Description}
        if clear:
            e.Clear()
        return res
    except Exception:
        return None
