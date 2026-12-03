"""3D modelling: parts/assemblies, sketches (drawn with draw_2d / annotate_2d), features, components."""
from __future__ import annotations
from typing import Any
from . import core
from .core import H, S, cast, conv_out, obj_of, enum_value, app7, active_doc, doc3d
from .reg import tool

PLANES = {"XY": "o3d_planeXOY", "XOY": "o3d_planeXOY", "XZ": "o3d_planeXOZ", "XOZ": "o3d_planeXOZ",
          "YZ": "o3d_planeYOZ", "YOZ": "o3d_planeYOZ"}
DIRS = {"normal": 0, "reverse": 1, "both": 2, "middle": 3}
END = {"blind": 0, "through_all": 1, "to_vertex": 2, "from_vertex": 3, "to_surface": 4, "from_surface": 5,
       "to_nearest": 6}


def _top():
    return doc3d().TopPart


def _mc(part=None):
    return cast(part or _top(), "IModelContainer")


def _plane(spec):
    if isinstance(spec, str) and spec.startswith("@"):
        return obj_of(spec)
    return _top().DefaultObject(enum_value(PLANES[str(spec).upper()]))


@tool
def part_info() -> dict:
    """Summary of the active 3D document: name, marking, material, mass, and top-level feature tree names."""
    d = doc3d()
    p = d.TopPart
    info = {"name": p.Name, "marking": p.Marking, "material": p.Material, "density": p.Density, "mass": p.Mass,
            "file": p.FileName, "doc_type": int(d.DocumentType)}
    try:
        feats = cast(p, "IFeature7").SubFeatures(0, False, False)
        info["features"] = []
        for f in (feats or []):
            f7 = cast(f, "IFeature7")
            info["features"].append({"name": f7.Name, "type": int(f7.FeatureType), "handle": conv_out(f7)["handle"]})
    except Exception as e:
        info["features_error"] = core.fmt_err(e)
    return info


@tool
def part_set(name: str | None = None, marking: str | None = None, material: str | None = None,
             density: float | None = None) -> dict:
    """Set part name / designation (marking) / material (+density g/cm3) of the top part."""
    p = _top()
    if name is not None: p.Name = name
    if marking is not None: p.Marking = marking
    if material is not None: p.SetMaterial(material, density if density is not None else p.Density)
    p.Update()
    return {"name": p.Name, "marking": p.Marking, "material": p.Material, "density": p.Density}


@tool
def model_rebuild() -> bool:
    """Rebuild the 3D model."""
    return bool(_top().RebuildModel(True))


@tool
def sketch_begin(plane: Any = "XY", name: str | None = None, offset_hidden: bool = False) -> dict:
    """Create a sketch on a plane ('XY'|'XZ'|'YZ' or a handle of a plane/planar face) and enter sketch-edit mode.
    While active, draw_2d / annotate_2d / objects_list operate on THIS sketch. Finish with sketch_end."""
    if S.sketch_doc is not None:
        raise RuntimeError("A sketch is already being edited; call sketch_end first")
    mc = _mc()
    sk = mc.Sketchs.Add()
    sk.Plane = _plane(plane)
    if name:
        sk.Name = name
    sk.Update()
    frag = sk.BeginEdit()
    if frag is None:
        raise RuntimeError("BeginEdit failed")
    S.sketch, S.sketch_doc = sk, frag
    return {"sketch": conv_out(sk), "name": sk.Name}


@tool
def sketch_end() -> dict:
    """Leave sketch-edit mode (commits the sketch). Returns the sketch handle."""
    if S.sketch is None:
        raise RuntimeError("No sketch is being edited")
    sk = S.sketch
    ok = sk.EndEdit()
    S.sketch = S.sketch_doc = None
    return {"ok": bool(ok), "sketch": conv_out(sk), "name": sk.Name}


@tool
def sketch_edit(sketch: str) -> dict:
    """Re-enter edit mode of an existing sketch handle."""
    sk = cast(obj_of(sketch), "ISketch")
    S.sketch_doc = sk.BeginEdit()
    S.sketch = sk
    return {"sketch": conv_out(sk)}


def _extrusion_like(coll_add_type, sketch, depth, direction, end_type, draft, draft_outward, depth2, thin=None,
                    cutlike=False):
    mc = _mc()
    e = mc.Extrusions.Add(enum_value(coll_add_type))
    e.Sketch = obj_of(sketch)
    e.Direction = DIRS[direction]
    e.SetSideParameters(True, END[end_type], depth, draft, draft_outward, None)
    if direction == "both" or depth2 is not None:
        e.SetSideParameters(False, END[end_type], depth2 if depth2 is not None else depth, draft, draft_outward, None)
    if thin:  # thin-wall: {"wall": mm, "type": "normal"|"reverse"|"both", "wall2": mm}
        tp = cast(e, "IThinParameters")
        tp.SetThinParameters(True, DIRS[thin.get("type", "normal")], thin.get("wall", 1),
                             thin.get("wall2", thin.get("wall", 1)))
    e.Update()
    return e


@tool
def extrude(sketch: str, depth: float, kind: str = "boss", direction: str = "normal", end_type: str = "blind",
            draft: float = 0.0, draft_outward: bool = False, depth2: float | None = None,
            thin: dict | None = None) -> dict:
    """Extrude a sketch. kind: base|boss (add material) or cut (remove). direction: normal|reverse|both|middle.
    end_type: blind|through_all|to_vertex|... depth in mm; depth2 = second direction depth for 'both';
    draft = taper angle (deg); thin = {wall, type:'normal'|'reverse'|'both', wall2} for thin-walled shape."""
    t = {"base": "o3d_baseExtrusion", "boss": "o3d_bossExtrusion", "cut": "o3d_cutExtrusion"}[kind]
    e = _extrusion_like(t, sketch, depth, direction, end_type, draft, draft_outward, depth2, thin)
    return {"ok": bool(e.Valid), "feature": conv_out(e), "name": e.Name}


@tool
def revolve(sketch: str, axis: str, angle: float = 360.0, kind: str = "boss", direction: str = "normal",
            thin: dict | None = None) -> dict:
    """Revolve a sketch profile around an axis. axis = handle of an axis line object inside the sketch
    (draw it with draw_2d type 'axis') or of a 3D axis. kind: base|boss|cut. angle in degrees."""
    t = {"base": "o3d_baseRotated", "boss": "o3d_bossRotated", "cut": "o3d_cutRotated"}[kind]
    mc = _mc()
    r = mc.Rotateds.Add(enum_value(t))
    r.Profile = obj_of(sketch)
    r.Axis = obj_of(axis)
    r.Direction = DIRS[direction]
    r.SetAngle(True, angle)
    if direction == "both":
        r.SetAngle(False, angle)
    r.Update()
    return {"ok": bool(r.Valid), "feature": conv_out(r), "name": r.Name}


@tool
def model_pick(x: float, y: float, z: float, types: list | None = None, first_level: bool = False,
               part: str | None = None) -> list:
    """Find model objects (faces, edges, vertices) near a 3D point. Returns handles with type codes
    (ksObj3dTypeEnum: o3d_face=6, o3d_edge=7, o3d_vertex=8). types: filter list of ints.
    In assemblies pass part=<component handle from component_list> and the point in that component's own coordinates."""
    p = cast(obj_of(part), "IPart7") if part else _top()
    objs = p.FindObjectsByPoint(x, y, z, first_level) or []
    out = []
    for o in objs:
        t = int(o.ModelObjectType)
        if types and t not in types:
            continue
        out.append({"obj_type": t, **conv_out(o)})
    return out


@tool
def model_faces(part: str | None = None, kind: str = "face", limit: int = 100) -> list:
    """Enumerate faces (kind='face') or edges (kind='edge') of a part/component (default: top part of the active doc).
    Returns handles plus surface/curve type, area / length, radius. Use in assemblies (part = handle from
    component_list) where model_pick by point does not reach component geometry."""
    p = cast(obj_of(part), "IPart7") if part else _top()
    objs = cast(p, "IFeature7").ModelObjects(enum_value("o3d_face" if kind == "face" else "o3d_edge")) or []
    out = []
    for i, o in enumerate(objs):
        if i >= limit:
            break
        rec = {"index": i, **conv_out(o)}
        try:
            if kind == "face":
                f = cast(o, "IFace")
                rec.update(surface=int(f.Surface3DType), area=round(f.GetArea(0), 4))
                try: rec["radius"] = f.Radius
                except Exception: pass
            else:
                e = cast(o, "IEdge")
                rec.update(curve=int(e.Curve3DType), length=round(e.GetLength(0), 4), straight=bool(e.IsStraight))
        except Exception as ex:
            rec["error"] = core.fmt_err(ex)
        out.append(rec)
    return out


@tool
def fillet(edges: list, radius: float, tangent: bool = True) -> dict:
    """Round edges. edges = handles of edges (see model_pick) or {'point':[x,y,z]} dicts to pick an edge by point."""
    f = _mc().Fillets.Add()
    f.BaseObjects = tuple(_edges(edges))
    f.Radius1 = radius
    f.Tangent = tangent
    f.Update()
    return {"ok": bool(f.Valid), "feature": conv_out(f), "name": f.Name}


@tool
def chamfer(edges: list, distance: float, distance2: float | None = None, angle: float | None = None) -> dict:
    """Chamfer edges: symmetric distance, or distance+distance2, or distance+angle (deg)."""
    c = _mc().Chamfers.Add()
    c.BaseObjects = tuple(_edges(edges))
    c.Distance1 = distance
    if angle is not None:
        c.BuildingType = 1
        c.Angle = angle
    else:
        c.Distance2 = distance if distance2 is None else distance2
    c.Update()
    return {"ok": bool(c.Valid), "feature": conv_out(c), "name": c.Name}


def _edges(edges):
    res = []
    for e in edges:
        if isinstance(e, dict) and "point" in e:
            x, y, z = e["point"]
            found = [o for o in (_top().FindObjectsByPoint(x, y, z, False) or []) if int(o.ModelObjectType) == 7]
            if not found:
                raise RuntimeError(f"no edge at {e['point']}")
            res.append(found[0])
        else:
            res.append(obj_of(e))
    return res


@tool
def feature_add(collection: str, args: list | None = None, props: dict | None = None) -> dict:
    """Generic creation of any model feature: collection = IModelContainer property name
    (Holes3D, Ribs, Shells, Inclines, Lofts, Evolutions, FeaturePatterns, Booleans, Cuts, Points3D, ...),
    args = arguments for Add (e.g. ['#ksObj3dTypeEnum.o3d_circularPattern'] for FeaturePatterns),
    props = properties to set ({'Diameter': 10, 'Depth': 20, 'BaseObjects': ['@h5']}). Then Update()."""
    coll = getattr(_mc(), collection)
    o = coll.Add(*[core.conv_in(a) for a in (args or [])])
    for k, v in (props or {}).items():
        core.set_member(o, k, v)
    o.Update()
    return {"ok": bool(o.Valid), "feature": conv_out(o), "name": o.Name}


@tool
def model_object_add(type: str, props: dict | None = None) -> dict:
    """Create a construction object via IModelContainer.AddObject(type): planes (o3d_planeOffset, o3d_plane3Points,
    o3d_planeAngle...), axes (o3d_axis2Points...), points. type = ksObj3dTypeEnum member name, props applied then Update()."""
    o = _mc().AddObject(enum_value(type))
    for k, v in (props or {}).items():
        core.set_member(o, k, v)
    o.Update()
    return {"feature": conv_out(o), "name": o.Name}


@tool
def feature_delete(handle: str) -> bool:
    """Delete a feature (extrusion, fillet, ...) by handle."""
    return bool(cast(obj_of(handle), "IFeature7").Delete())


@tool
def feature_edit(handle: str, props: dict) -> dict:
    """Modify properties of a feature and rebuild. e.g. {'Depth': 30} (for extrusions: use kompas_call SetSideParameters)."""
    o = obj_of(handle)
    for k, v in props.items():
        core.set_member(o, k, v)
    o.Update()
    return {"valid": bool(o.Valid)}


# ----------------------------------------------------------------- assembly
@tool
def component_add(path: str, x: float = 0, y: float = 0, z: float = 0, fixed: bool = False,
                  external: bool = True) -> dict:
    """Insert a component (.m3d/.a3d) into the active assembly at (x,y,z) mm. fixed=True fixes it in place."""
    top = _top()
    p = top.Parts.AddFromFile(path, external, True)
    if p is None:
        raise RuntimeError(f"Cannot insert {path}")
    pl = p.Placement
    pl.SetOrigin(x, y, z)
    p.UpdatePlacement(True)
    if fixed:
        p.Fixed = True
    return {"name": p.Name, "part": conv_out(p)}


@tool
def component_list() -> list:
    """List the components of the top-level assembly."""
    parts = _top().Parts
    out = []
    for i in range(parts.Count):
        p = parts.Part(i)
        out.append({"index": i, "name": p.Name, "marking": p.Marking, "file": p.FileName, "fixed": bool(p.Fixed),
                    "handle": conv_out(p)["handle"]})
    return out


@tool
def mate_add(type: str, objects: list, props: dict | None = None) -> dict:
    """Add an assembly mate (constraint). type = MateConstraintType enum member (e.g. 'mc_Coincidence',
    'mc_Concentric', 'mc_Distance', 'mc_Parallel', 'mc_Perpendicular', 'mc_Angle', 'mc_Fixed' - see enum_lookup('mc_'));
    objects = handles of faces/edges/planes/axes to constrain (use model_pick)."""
    m = cast(active_doc(), "IKompasDocument3D1").MateConstraints
    mate = m.Add(enum_value(type))
    mate.BaseObject1 = obj_of(objects[0])
    if len(objects) > 1:
        mate.BaseObject2 = obj_of(objects[1])
    mate = cast(mate, "IMateConstraint3D")
    for k, v in (props or {}).items():
        core.set_member(mate, k, v)
    mate.Update()
    return {"valid": bool(mate.Valid), "mate": conv_out(mate)}


@tool
def symbols_3d() -> dict:
    """Handle of ISymbols3DContainer for the active 3D part (3D dimensions, roughness, leaders, tolerances):
    create items with kompas_call on its collections (LineDimensions3D.Add(), Leaders3D, Roughs3D, Bases3D...)."""
    return conv_out(cast(_top(), "ISymbols3DContainer"))


@tool
def kompas_command(command_id: int, document_frame: bool = True) -> bool:
    """Execute a raw KOMPAS command by id (like a toolbar button), e.g. standard view orientations,
    zoom, shaded modes. Use for functions with no COM API."""
    if document_frame:
        f = active_doc().DocumentFrames.Item(0)
        return bool(f.ExecuteKompasCommand(command_id, False))
    return bool(app7().ExecuteKompasCommand(command_id, False))


@tool
def model_orientations(set_current: str | None = None) -> list:
    """List named view orientations of the ACTIVE 3D document ('#Спереди', '#Сверху', '#Изометрия', ... plus user ones);
    set_current = name to rotate the 3D window to that orientation. Names are what view_add_projection expects."""
    d = doc3d()
    a5 = core.app5()
    d3 = a5.ActiveDocument3D
    if d3 is None:
        raise RuntimeError("API5 has no active 3D document")
    col = d3.GetViewProjectionCollection()
    names = []
    for i in range(col.GetCount()):
        n = col.GetByIndex(i).name
        if n:
            names.append(n)
    if set_current:
        p = col.GetByName(set_current, 0, 0)
        if p is None:
            raise KeyError(f"orientation {set_current} not found; available: {names}")
        p.SetCurrent()
    return names


@tool
def annotate_3d(items: list) -> list:
    """3D annotations on the active part/assembly. Every item needs the plane the symbol lies in:
    plane = 'XY'|'XZ'|'YZ' (default 'XZ') or a handle of a plane/planar face. Invalid symbols (Valid=False,
    which would put the model into an error state) are deleted and reported as errors.
    items (dicts with 'type'):
      dim_linear {obj1:'@face/edge/vertex', obj2:'@...', plane}
      rough      {xyz:[x,y,z] point on the face, base:'@face', shelf:[x,y,z], plane}
      base       {xyz:[x,y,z] point on the face, base:'@face', text:'A', end:[x,y,z], pos:[x,y,z], plane}
    Any item accepts props{}. Other symbol kinds: symbols_3d + kompas_call (set BasePlane and PositionObject!)."""
    top = _top()
    sc3 = cast(top, "ISymbols3DContainer")
    out = []
    for i, it in enumerate(items):
        o = None
        try:
            t = it["type"]
            plane = it.get("plane", "XZ")
            pobj = _plane(plane)
            ptype = enum_value(PLANES[plane.upper()]) if isinstance(plane, str) and not plane.startswith("@") else None
            if t == "dim_linear":
                o = cast(sc3.LineDimensions3D.Add(enum_value(it.get("kind", "o3d_lineDimension3D"))), "ILineDimension3D")
                o.Object1 = obj_of(it["obj1"]); o.Object2 = obj_of(it["obj2"]); o.Plane = pobj
            elif t == "rough":
                o = sc3.Roughs3D.Add()
                if ptype: o.BasePlane = ptype
                o.PositionObject = pobj
                o.SetBasePosition(*it["xyz"], obj_of(it["base"]))
                o.SetShelfPosition(*it.get("shelf", [it["xyz"][0] + 10, it["xyz"][1], it["xyz"][2] + 10]))
            elif t == "base":
                o = sc3.Bases3D.Add()
                if ptype: o.BasePlane = ptype
                o.PositionObject = pobj
                o.Text.Str = it.get("text", "A")
                x, y, z = it["xyz"]
                o.SetBranchBeginPoint(x, y, z, obj_of(it["base"]))
                o.SetBranchEndPoint(*it.get("end", [x + 10, y, z - 5]))
                o.SetPosition(*it.get("pos", [x + 12, y, z - 7]))
            elif t in ("dim_radial", "dim_diametral"):
                coll = sc3.RadialDimensions3D if t == "dim_radial" else sc3.DiametralDimensions3D
                o = coll.Add()
                o.Object1 = obj_of(it["face"])            # cylindrical / spherical face
                o.PlaneObject = pobj
                if "surface_point" in it: o.SetSurfacePoint(*it["surface_point"])
                if "center" in it: o.SetCenterPoint(*it["center"])
                if "angle" in it: o.Angle = it["angle"]
                if "shelf" in it: o.DimensionType = it["shelf"]
            elif t == "dim_angular":
                o = sc3.AngleDimensions3D.Add()
                o.Object1 = obj_of(it["obj1"]); o.Object2 = obj_of(it["obj2"])   # planar faces / edges
                if "radius" in it: o.Length = it["radius"]
                if "center" in it: o.SetCenterPoint(*it["center"])
                if "type" in it.get("props", {}): pass
            elif t == "leader":
                o = sc3.Leaders3D.Add(enum_value(it.get("kind", "o3d_leader3D")))
                if ptype: o.BasePlane = ptype
                o.PositionObject = pobj
                br = cast(o, "IBranchs3D")
                br.SetBranchBeginPoint(*it["shelf"])      # where the shelf with the text starts
                br.AddBranchByPoint(*it["tip"], obj_of(it["base"]))  # arrow tip point on the base face/edge
                if "text" in it:
                    cast(o, "ILeader").TextOnShelf.Str = it["text"]
                if "arrow" in it: o.ArrowType = enum_value(it["arrow"])
            else:
                raise KeyError(f"unknown 3D annotation {t}")
            for k, v in (it.get("props") or {}).items():
                core.set_member(o, k, v)
            o.Update()
            if not o.Valid:
                raise RuntimeError("symbol is invalid (check plane / base objects / points lie on the base face)")
            out.append({"i": i, "type": t, **conv_out(o)})
        except Exception as e:
            if o is not None:
                try: cast(o, "IFeature7").Delete()
                except Exception: pass
            out.append({"i": i, "type": it.get("type"), "error": core.fmt_err(e)})
    return out
