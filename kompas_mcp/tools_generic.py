"""Generic COM access over the whole KOMPAS API (API7 + API5) and API catalog search."""
from __future__ import annotations
from typing import Any
from . import core
from .core import H, conv_in, conv_out, obj_of
from .reg import tool


@tool
def kompas_connect(visible: bool = True, new_instance: bool = False) -> dict:
    """Start KOMPAS-3D (or attach to the running one) via COM API7. Returns version info."""
    a = core.connect(visible, new_instance)
    return {"name": a.ApplicationName(True), "visible": bool(a.Visible), "documents": a.Documents.Count,
            "app": conv_out(a)}


@tool
def kompas_status() -> dict:
    """State of the connection: version, open documents, active document, active 3D sketch, handle count."""
    a = core.app7()
    docs = []
    for i in range(a.Documents.Count):
        d = a.Documents.Item(i)
        docs.append({"index": i, "name": d.Name, "path": d.PathName, "type": int(d.DocumentType),
                     "active": bool(d.Active), "changed": bool(d.Changed)})
    return {"name": a.ApplicationName(True), "documents": docs,
            "sketch_edit_active": core.S.sketch_doc is not None, "handles": len(H)}


@tool
def kompas_quit(save_nothing: bool = True) -> str:
    """Close KOMPAS-3D. Unsaved documents are closed WITHOUT saving unless they were saved before."""
    core.app7().Quit()
    core.S.app7 = None
    H.release()
    return "quit"


@tool
def kompas_get(handle: str, member: str, args: list | None = None) -> Any:
    """Read a property (or call a getter-with-arguments like Item(1)) on a COM object.
    handle: '@h3'. Missing members are auto-resolved by QueryInterface to another interface of the same object.
    args may contain '@hN' handles and '#EnumName.member' enum constants."""
    return conv_out(core.get_member(obj_of(handle), member, args))


@tool
def kompas_set(handle: str, member: str, value: Any, index_args: list | None = None) -> str:
    """Set a property on a COM object. value may be a number/string/bool, '@hN' handle or '#Enum.member'.
    index_args: for indexed properties like Depth(Normal)/Angle(Normal) pass the index args, e.g. [true]."""
    core.set_member(obj_of(handle), member, value, index_args)
    return "ok"


@tool
def kompas_set_many(handle: str, props: dict, update: bool = True) -> str:
    """Set several properties at once; then call Update() if the object has it."""
    o = obj_of(handle)
    for k, v in props.items():
        core.set_member(o, k, v)
    if update:
        try:
            o.Update()
        except Exception:
            pass
    return "ok"


@tool
def kompas_call(handle: str, method: str, args: list | None = None) -> Any:
    """Call a method on a COM object. [out] parameters of the COM method are returned in the result list.
    args may contain '@hN' handles and '#EnumName.member' enum constants; lists become VARIANT arrays."""
    return conv_out(core.call_member(obj_of(handle), method, args))


@tool
def kompas_cast(handle: str, interface: str) -> dict:
    """QueryInterface a handle to a named kAPI7 interface (e.g. 'IDrawingContainer', 'ISymbols2DContainer',
    'IKompasDocument2D', 'IDimensionText'). Returns a new handle."""
    return conv_out(core.cast(obj_of(handle), interface))


@tool
def kompas_interfaces(handle: str) -> list:
    """List all kAPI7 interfaces a COM object supports (use with kompas_cast / api_describe to find the
    interface that owns the members you need)."""
    return core.supported_interfaces(obj_of(handle))


@tool
def kompas_release(handle: str | None = None) -> int:
    """Forget a handle (or all handles when omitted). Does not delete anything in KOMPAS."""
    return H.release(handle)


@tool
def kompas_api5(path: str, method: str | None = None, args: list | None = None) -> Any:
    """Legacy API5 access. path='' -> application ksApplication handle. Otherwise call `method` on handle path.
    Typical: kompas_api5('') -> app; kompas_call(app,'Document2D') -> ksDocument2D; then kompas_call(doc,'ksLineSeg',[0,0,10,10,1])."""
    if not path:
        return conv_out(core.app5())
    return conv_out(core.call_member(obj_of(path), method, args))


@tool
def api_search(query: str, library: str | None = None, kind: str | None = None, limit: int = 25) -> list:
    """Search the KOMPAS API catalog (names of interfaces, members, enums) built from the type libraries.
    library: kAPI7|kAPI5|kAPI2D5COM|kAPI3D5COM|ksConstants|ksConstants3D. kind: interface|enum|coclass.
    Matches interface/enum names first, then member names."""
    q = query.lower()
    res = []
    for lib, items in core.catalog().items():
        if library and lib != library:
            continue
        for n, e in items.items():
            if kind and e["kind"] != kind and not (kind == "interface" and e["kind"] == "dispatch"):
                continue
            if q in n.lower():
                res.append({"lib": lib, "name": n, "kind": e["kind"]})
        if len(res) >= limit:
            break
    if len(res) < limit:
        for lib, items in core.catalog().items():
            if library and lib != library:
                continue
            for n, e in items.items():
                for m in e.get("members", []):
                    if q in m[0].lower():
                        res.append({"lib": lib, "name": n, "member": f"{m[0]} ({m[1]})"})
                        break
                if len(res) >= limit:
                    break
    return res[:limit]


@tool
def api_describe(name: str, library: str | None = None) -> dict:
    """Describe an interface (all members with signatures) or enum (all values) from the API catalog."""
    for lib, items in core.catalog().items():
        if library and lib != library:
            continue
        if name in items:
            e = items[name]
            skip = {"QueryInterface", "AddRef", "Release", "GetTypeInfoCount", "GetTypeInfo", "GetIDsOfNames", "Invoke"}
            out = {"lib": lib, "name": name, "kind": e["kind"]}
            if e["kind"] == "enum":
                out["values"] = e["values"]
            else:
                out["members"] = [f"{m[0]}[{m[1]}]({', '.join(m[3])}) -> {m[2]}" for m in e.get("members", [])
                                  if m[0] not in skip]
                if e.get("implements"):
                    out["implements"] = e["implements"]
            return out
    raise KeyError(f"{name} not found in catalog")


@tool
def enum_lookup(query: str) -> list:
    """Find enum constants by (part of) enum or member name, e.g. 'ksLinD', 'DocumentFormat', 'o3d_plane'.
    Use values via '#EnumName.member' in kompas_* arguments."""
    return core.enum_search(query)


@tool
def diagnose(clear_error: bool = True) -> dict:
    """Find out what is wrong in the active document WITHOUT screenshots (the red '!' in the tree):
    * KOMPAS' own last error (code + description),
    * 3D part/assembly: every feature with ObjectError / State / Valid, flagged when broken,
    * drawing/fragment: per view - source file, object count, invalid objects found in the view.
    Call it after operations that may leave the model or drawing in an error state."""
    out = {"kompas_error": core.kompas_error(clear_error)}
    d = core.active_doc()
    t = int(d.DocumentType)
    out["document"] = {"name": d.Name, "type": t}
    if t in (4, 5):
        top = core.doc3d(d).TopPart
        problems, items = [], []

        def walk(feat, depth=0):
            for s in (feat.SubFeatures(0, False, False) or []):
                f = core.cast(s, "IFeature7")
                rec = {"name": f.Name, "type": int(f.FeatureType), "error": int(f.ObjectError), "state": int(f.State)}
                try:
                    rec["valid"] = bool(f.Valid)
                except Exception:
                    pass
                items.append(rec)
                if rec["error"] or rec.get("valid") is False:
                    problems.append(rec)
                if depth < 3 and rec["type"] in (143,):
                    walk(f, depth + 1)
        walk(core.cast(top, "IFeature7"))
        out.update(features=items, problems=problems, ok=not problems)
    else:
        d2 = core.doc2d(d)
        views, bad_total = [], 0
        vs = d2.ViewsAndLayersManager.Views
        for i in range(vs.Count):
            v = core.cast(vs.Item(i), "IView")
            rec = {"number": int(v.Number), "name": v.Name, "objects": int(v.ObjectCount), "invalid": []}
            try:
                rec["source"] = core.cast(v, "IAssociationView").SourceFileName
            except Exception:
                pass
            for factory, names in ((core.dc, ["LineSegments", "Circles", "Arcs", "Hatches", "DrawingTexts"]),
                                   (core.sc, ["LineDimensions", "RadialDimensions", "DiametralDimensions",
                                              "AngleDimensions", "Roughs", "Leaders", "Bases", "CutLines"])):
                try:
                    c = factory(int(v.Number))
                except Exception:
                    continue
                for n in names:
                    try:
                        coll = getattr(c, n)
                        for k in range(coll.Count):
                            if not coll.Item(k).Valid:
                                rec["invalid"].append(f"{n}[{k}]")
                    except Exception:
                        pass
            bad_total += len(rec["invalid"])
            views.append(rec)
        out.update(views=views, ok=bad_total == 0)
    return out
