"""Documents, sheets / frames / title block, views, layers."""
from __future__ import annotations
import os
from typing import Any
from . import core
from .core import H, cast, conv_out, obj_of, doc2d, active_doc, app7
from .reg import tool

DOC_TYPES = {"drawing": 1, "fragment": 2, "specification": 3, "part": 4, "assembly": 5, "text": 6,
             "tech_assembly": 7}
FORMATS = {"A0": 0, "A1": 1, "A2": 2, "A3": 3, "A4": 4, "A5": 5, "USER": 6}


def _doc_info(d):
    return {"name": d.Name, "path": d.PathName, "type": int(d.DocumentType), "active": bool(d.Active),
            "changed": bool(d.Changed)}


def _find_doc(ref):
    a = app7()
    if ref is None:
        return active_doc()
    if isinstance(ref, str) and ref.startswith("@"):
        return H.get(ref)
    if isinstance(ref, int):
        return a.Documents.Item(ref)
    for i in range(a.Documents.Count):
        d = a.Documents.Item(i)
        if d.Name == ref or d.PathName == ref:
            return d
    raise KeyError(f"document not found: {ref}")


# ------------------------------------------------------------------ documents
@tool
def doc_new(type: str = "drawing", template: str | None = None, visible: bool = True) -> dict:
    """Create a document. type: drawing|fragment|specification|part|assembly|text|tech_assembly.
    template: optional path to a template file (.cdt/.frw/.m3d/.a3d...) - then the document is created from it."""
    a = app7()
    if template:
        d = a.Documents.AddNewDocumentFromTemplate(template)
    else:
        d = a.Documents.Add(DOC_TYPES[type.lower()], visible)
    core.S.sketch_doc = None
    return {**_doc_info(d), "doc": conv_out(d)}


@tool
def doc_open(path: str, visible: bool = True, read_only: bool = False) -> dict:
    """Open an existing KOMPAS document (.cdw .frw .m3d .a3d .spw ...)."""
    d = app7().Documents.Open(path, visible, read_only)
    if d is None:
        raise RuntimeError(f"Cannot open {path}")
    d.Active = True
    core.S.sketch_doc = None
    return {**_doc_info(d), "doc": conv_out(d)}


@tool
def doc_list() -> list:
    """List open documents."""
    a = app7()
    return [{"index": i, **_doc_info(a.Documents.Item(i))} for i in range(a.Documents.Count)]


@tool
def doc_activate(document: Any) -> dict:
    """Make a document active. document: index, name, full path or '@hN' handle."""
    d = _find_doc(document)
    d.Active = True
    core.S.sketch_doc = None
    return _doc_info(d)


@tool
def doc_save(document: Any = None) -> str:
    """Save a document (active by default)."""
    _find_doc(document).Save()
    return "saved"


@tool
def doc_save_as(path: str, document: Any = None) -> str:
    """Save with a new name. The extension picks the format: .cdw/.frw/.m3d/.a3d natively; also
    .pdf .dxf .dwg .jpg .png .bmp .step/.stp .iges .sat .x_t .stl ... when KOMPAS has the converter."""
    _find_doc(document).SaveAs(path)
    return "saved: " + path


@tool
def doc_close(document: Any = None, save: bool = False) -> bool:
    """Close a document. save=False discards changes (DocumentCloseOptions: 0 = do not save, 1 = save)."""
    d = _find_doc(document)
    core.S.sketch_doc = None
    return bool(d.Close(1 if save else 0))


@tool
def doc_zoom_all() -> str:
    """Zoom the active document window to fit everything."""
    f = active_doc().DocumentFrames.Item(0)
    f.ZoomPrevNextOrAll(2)  # ZoomTypeEnum: 2 = all
    return "ok"


# ------------------------------------------------------------------ sheets / frame / title block
def sheet_origin_x(index: int) -> float:
    """X offset of a sheet in document coordinates: sheets of a drawing are laid out one after another along X."""
    ls = doc2d(active_doc()).LayoutSheets
    x = 0.0
    for i in range(min(index, ls.Count)):
        x += ls.Item(i).Format.FormatWidth
    return x


def _sheet(n):
    d = doc2d(active_doc())
    return d.LayoutSheets.Item(n)


@tool
def sheet_list() -> list:
    """List sheets of the active drawing: format, orientation, multiplicity, frame/title block library and style."""
    ls = doc2d(active_doc()).LayoutSheets
    out = []
    for i in range(ls.Count):
        s = ls.Item(i)
        f = s.Format
        out.append({"index": i, "number": i + 1, "format": int(f.Format), "multiplicity": int(f.FormatMultiplicity),
                    "vertical": bool(f.VerticalOrientation), "width": f.FormatWidth, "height": f.FormatHeight,
                    "layout_library": s.LayoutLibraryFileName, "layout_style": s.LayoutStyleNumber,
                    "sheet_type": int(s.SheetType), "origin_x": sheet_origin_x(i)})
    return out


@tool
def sheet_configure(index: int = 0, format: str | None = None, multiplicity: int | None = None,
                    vertical: bool | None = None, width: float | None = None, height: float | None = None,
                    layout_library: str | None = None, layout_style: float | None = None) -> dict:
    """Configure a sheet: format A0..A5/USER, multiplicity, orientation, user width/height (format USER), and
    the frame + title block style: layout_library (e.g. E:\\Program Files\\KOMPAS\\Sys\\graphic.lyt) and
    layout_style (style number: 1 = 'Чертёж констр. Первый лист ГОСТ 2.104-2006', 2 = following sheets...)."""
    s = _sheet(index)
    f = s.Format
    if format is not None:
        f.Format = FORMATS[format.upper()]
    if multiplicity is not None:
        f.FormatMultiplicity = multiplicity
    if vertical is not None:
        f.VerticalOrientation = vertical
    if width is not None:
        f.FormatWidth = width
    if height is not None:
        f.FormatHeight = height
    if layout_library is not None:
        s.LayoutLibraryFileName = layout_library
    if layout_style is not None:
        s.LayoutStyleNumber = layout_style
    s.Update()
    return sheet_list()[index]


@tool
def sheet_add(format: str = "A4", vertical: bool = False) -> dict:
    """Append a sheet to the drawing."""
    ls = doc2d(active_doc()).LayoutSheets
    s = ls.Add()
    s.Format.Format = FORMATS[format.upper()]
    s.Format.VerticalOrientation = vertical
    s.Update()
    return sheet_list()[ls.Count - 1]


@tool
def sheet_remove(index: int) -> bool:
    """Delete a sheet by index."""
    return bool(_sheet(index).Delete())


@tool
def stamp_get(index: int = 0, columns: list | None = None) -> dict:
    """Read title-block (stamp) cell texts. Cells are addressed by column id (1..~110: 1=drawing name,
    2=designation, 3=mass, 4=scale, 6=material, 9=organisation, 110=developer ... depends on the style).
    columns omitted -> scans ids 1..130 and returns non-empty ones."""
    st = _sheet(index).Stamp
    res = {}
    for i in (columns or range(1, 131)):
        try:
            t = st.Text(i)
            if t is not None:
                s = t.Str
                if s or columns:
                    res[int(i)] = s
        except Exception:
            pass
    return res


@tool
def stamp_set(values: dict, index: int = 0) -> dict:
    """Fill the title block of a sheet. values: {cell_id: text}. Cell ids of the standard ГОСТ 2.104 first-sheet stamp
    (verified on screen): 1 наименование, 2 обозначение, 3 материал, 5 масса, 6 масштаб, 8 листов, 9 организация,
    10 название роли в 4-й строке, 31 «Копировал», 32 формат, 40/41/42 литеры, 110..115 фамилии (Разраб., Пров.,
    Т.контр., роль 10, Н.контр., Утв.), 120..125 подписи, 130 дата. Better: set document properties with
    doc_property_set (it feeds cells 1,2,3,110...). Use stamp_get to discover ids of other styles."""
    st = _sheet(index).Stamp
    for k, v in values.items():
        st.Text(int(k)).Str = str(v)
    st.Update()
    return stamp_get(index, [int(k) for k in values])


# ------------------------------------------------------------------ views
def _view_info(v):
    return {"number": int(v.Number), "name": v.Name, "x": v.X, "y": v.Y, "scale": v.Scale, "angle": v.Angle,
            "current": bool(v.Current), "visible": bool(v.Visible), "color": int(v.Color),
            "objects": int(v.ObjectCount), "type": int(v.Type), "handle": conv_out(v)["handle"]}


@tool
def view_list() -> list:
    """List the views of the active drawing/fragment."""
    vs = doc2d().ViewsAndLayersManager.Views
    out = []
    for i in range(vs.Count):
        v = cast(vs.Item(i), "IView")
        try:
            out.append(_view_info(v))
        except Exception as e:
            out.append({"index": i, "error": core.fmt_err(e)})
    return out


@tool
def view_create(x: float = 0, y: float = 0, scale: float = 1.0, name: str | None = None, angle: float = 0,
                number: int | None = None, make_current: bool = True, sheet: int = 0) -> dict:
    """Create an arbitrary 2D view with its own origin (x,y on the sheet), scale and rotation angle (degrees).
    sheet = sheet index (0-based): x is then measured from that sheet's left edge."""
    x += sheet_origin_x(sheet)
    vs = doc2d().ViewsAndLayersManager.Views
    v = cast(vs.Add(1), "IView")  # vt_Normal
    if number is None:
        number = max([int(cast(vs.Item(i), "IView").Number) for i in range(vs.Count)] + [0]) + 1
    v.Number = number
    v.X, v.Y, v.Scale, v.Angle = x, y, scale, angle
    v.Name = name or f"Вид {number}"
    if make_current:
        v.Current = True
    v.Update()
    return _view_info(v)


@tool
def view_modify(view: int, x: float | None = None, y: float | None = None, scale: float | None = None,
                angle: float | None = None, name: str | None = None, visible: bool | None = None,
                current: bool | None = None, color: int | None = None) -> dict:
    """Change view properties (view = view number)."""
    v = core.find_view(doc2d(), view)
    for k, val in (("X", x), ("Y", y), ("Scale", scale), ("Angle", angle), ("Name", name), ("Visible", visible),
                   ("Current", current), ("Color", color)):
        if val is not None:
            setattr(v, k, val)
    v.Update()
    return _view_info(v)


@tool
def view_set_current(view: int) -> dict:
    """Make a view current (subsequent draw/annotate calls go to it)."""
    v = core.find_view(doc2d(), view)
    v.Current = True
    v.Update()
    return _view_info(v)


@tool
def view_delete(view: int) -> bool:
    """Delete a view with its contents."""
    return bool(core.find_view(doc2d(), view).Delete())


@tool
def view_add_standard(model_path: str, projections: list | None = None, x: float = 100, y: float = 100,
                      scale: float = 1.0, dx: float = 100, dy: float = 100,
                      projection_name: str = "#Спереди", sheet: int = 0) -> dict:
    """Insert standard associative views of a 3D model (.m3d/.a3d) into the active drawing: the front view
    (projection_name, e.g. '#Спереди') at (x,y) plus the other standard projection types offset by dx/dy.
    projections: names or codes - front=1, rear=2, top=3, bottom=4, left=5, right=6, iso=7 (ksRelativeProjectionTypeEnum);
    KOMPAS places them by the projection scheme. If projections omitted, a front view only is created.
    For full control create views with view_add_projection."""
    names = {"front": 1, "rear": 2, "back": 2, "top": 3, "up": 3, "bottom": 4, "down": 4, "left": 5, "right": 6, "iso": 7}
    projections = [names[p] if isinstance(p, str) else int(p) for p in (projections or [])]
    x += sheet_origin_x(sheet)
    vs = doc2d().ViewsAndLayersManager.Views
    ok = vs.AddStandartViews(model_path, projection_name, tuple(projections or ()), x, y, scale, dx, dy)
    return {"ok": bool(ok), "views": view_list()}


@tool
def view_add_projection(model_path: str, projection_name: str = "#Спереди", x: float = 100, y: float = 100,
                        scale: float = 1.0, angle: float = 0, name: str | None = None,
                        hidden_lines: bool = False, hidden_lines_visible: bool = False,
                        projection_link: bool = False, section: bool = False, sheet: int = 0) -> dict:
    """Create one associative view from a 3D model: projection_name is a named orientation in the model
    ('#Спереди', '#Сзади', '#Сверху', '#Снизу', '#Слева', '#Справа', '#Изометрия', '#Диметрия' or a user orientation name; list them with model_orientations).
    hidden_lines: show hidden (dashed) lines."""
    x += sheet_origin_x(sheet)
    vs = doc2d().ViewsAndLayersManager.Views
    v = vs.Add(3)  # vt_Standart => associative standard view
    av = cast(v, "IAssociationView")
    av.SourceFileName = model_path
    av.ProjectionName = projection_name
    av.X, av.Y, av.Scale, av.Angle = x, y, scale, angle
    if name:
        av.Name = name
    av.HiddenLines = hidden_lines
    av.HiddenLinesVisible = hidden_lines_visible
    av.ProjectionLink = projection_link
    av.Update()
    return _view_info(cast(v, "IView"))


# ------------------------------------------------------------------ layers
def _layers(view=None):
    """Layers belong to a view (IView.Layers); default = the current view."""
    return core.find_view(doc2d(), view).Layers


@tool
def layer_list(view: int | None = None) -> list:
    """List layers of a view (default: current view)."""
    ls = _layers(view)
    out = []
    for i in range(ls.Count):
        l = cast(ls.Item(i), "ILayer")
        out.append({"number": int(l.LayerNumber), "name": l.Name, "visible": bool(l.Visible),
                    "background": bool(l.Background), "current": bool(l.Current), "color": int(l.Color),
                    "printable": bool(l.Printable), "objects": int(l.ObjectCount)})
    return out


@tool
def layer_create(name: str, color: int | None = None, make_current: bool = False, view: int | None = None) -> dict:
    """Create a layer in a view (default: current view)."""
    ls = _layers(view)
    l = ls.Add()
    l.Name = name
    if color is not None:
        l.Color = color
    if make_current:
        l.Current = True
    l.Update()
    return {"number": int(l.LayerNumber), "name": l.Name}


@tool
def layer_modify(number: int, name: str | None = None, visible: bool | None = None, background: bool | None = None,
                 current: bool | None = None, color: int | None = None, printable: bool | None = None,
                 view: int | None = None) -> str:
    """Change layer state by layer number (in a view; default current)."""
    ls = _layers(view)
    l = ls.LayerByNumber(number)
    for k, v in (("Name", name), ("Visible", visible), ("Background", background), ("Current", current),
                 ("Color", color), ("Printable", printable)):
        if v is not None:
            setattr(l, k, v)
    l.Update()
    return "ok"


@tool
def layer_delete(number: int, view: int | None = None) -> bool:
    """Delete a layer by number."""
    ls = _layers(view)
    return bool(ls.LayerByNumber(number).Delete())


# ------------------------------------------------------------------ derived views, tech requirements, properties
@tool
def view_add_derived(kind: str, base_view: int, marker: str | None = None, x: float = 200, y: float = 150,
                     scale: float | None = None, name: str | None = None, hatch_same: bool = False,
                     projection_link: bool | None = None, sheet: int = 0) -> dict:
    """Create a view derived from an associative view: kind = 'section' (разрез/сечение, marker = cutline handle
    from annotate_2d type 'cutline' made in the BASE view), 'arrow' (вид по стрелке, marker = view_pointer handle),
    'remote' (выносной элемент, marker = remote element handle), 'projection' (проекционный вид; placed at x,y
    to the side of the base view). base_view = number of the base view. scale defaults to the base scale.
    projection_link: default True for projection/section, False for arrow/remote; when True KOMPAS keeps the view
    aligned with the base view and may ignore x,y."""
    x += sheet_origin_x(sheet)
    vt = {"projection": 4, "arrow": 5, "remote": 6, "section": 7}[kind]
    vs = doc2d().ViewsAndLayersManager.Views
    base = core.find_view(doc2d(), base_view)
    v = vs.Add(vt)
    av = cast(v, "IAssociationView")
    try:
        src = cast(base, "IAssociationView").SourceFileName
        if src:
            av.SourceFileName = src
    except Exception:
        pass
    av.BaseView = base
    if marker:
        av.BaseObject = obj_of(marker)
    if kind == "section":
        av.Section = True
        av.SameHatch = hatch_same
    if projection_link is None:  # a projection link pins the view to the base view and IGNORES x,y
        projection_link = kind in ("projection", "section")
    av.ProjectionLink = projection_link
    av.X, av.Y = x, y
    av.Scale = scale if scale is not None else base.Scale
    nums = [int(cast(vs.Item(i), "IView").Number) for i in range(vs.Count)]
    av.Number = max(nums + [0]) + 1
    if name:
        av.Name = name
    if not av.Update():
        raise RuntimeError("derived view was not built (Update=False): check marker/base view")
    return _view_info(cast(v, "IView"))


@tool
def techreq_set(text: str) -> dict:
    """Set the technical requirements block ('Технические требования') of the drawing; lines separated by 
.
    KOMPAS places it automatically in FREE space inside the frame (A3 landscape: right side, x 235..410). If the
    sheet is already full the block is pushed outside the frame - the result then has a 'warning'; create the
    requirements before placing views/tables or keep a free area of about 175 mm width."""
    doc = core.active_doc()
    td = cast(doc, "IDrawingDocument").TechnicalDemand
    td.Text.Str = text
    td.Update()
    res = {"created": bool(td.IsCreated), "text": td.Text.Str}
    try:
        gx1, gy1, gx2, gy2 = td.BlocksGabarits
        ok, left, top, right, bottom = cast(doc, "IKompasDocument2D").LayoutSheets.Item(0).GetPlaceInsideFrames(0, 0, 0, 0)
        res["bounds"] = [gx1, gy1, gx2, gy2]
        res["frame"] = [left, bottom, right, top]
        if gx1 < left or gx2 > right or gy1 < bottom or gy2 > top:
            res["warning"] = "technical requirements block is outside the frame: no free space on the sheet"
    except Exception:
        pass
    return res


def _props(doc):
    pm = cast(app7(), "IPropertyMng")
    return pm, [cast(p, "IProperty") for p in (pm.GetProperties(doc) or [])]


@tool
def doc_property_list(values: bool = True) -> list:
    """List the properties of the active document (Обозначение, Наименование, Масса, Материал, Разработал, ...)
    with current values. They feed the title block, so setting them is the clean way to fill it."""
    doc = core.active_doc()
    pm, props = _props(doc)
    keeper = cast(doc, "IPropertyKeeper")
    out = []
    for p in props:
        rec = {"name": p.Name, "id": p.Id, "read_only": bool(p.ReadOnly)}
        if values:
            try:
                r = keeper.GetPropertyValue(p, None, False, None)
                rec["value"] = r[1] if isinstance(r, tuple) and len(r) > 1 else r
            except Exception as e:
                rec["value"] = f"<{core.fmt_err(e)}>"
        out.append(rec)
    return out


@tool
def doc_property_set(values: dict) -> dict:
    """Set document properties by name, e.g. {"Обозначение":"АБВГ.123456.001","Наименование":"Вал",
    "Материал":"Сталь 45","Разработал":"Иванов"}. Returns what was written / not found."""
    doc = core.active_doc()
    pm, props = _props(doc)
    keeper = cast(doc, "IPropertyKeeper")
    byname = {p.Name: p for p in props}
    res = {"set": {}, "not_found": [], "failed": {}}
    for k, v in values.items():
        p = byname.get(k)
        if p is None:
            res["not_found"].append(k)
            continue
        try:
            if keeper.SetPropertyValue(p, v, False):
                res["set"][k] = v
            else:
                res["failed"][k] = "SetPropertyValue returned False"
        except Exception as e:
            res["failed"][k] = core.fmt_err(e)
    return res


@tool
def doc_rebuild(full: bool = False) -> bool:
    """Rebuild the active drawing/fragment (apply constraints, refresh views after the 3D model changed).
    full=True does a complete rebuild."""
    d1 = cast(core.active_doc(), "IKompasDocument2D1")
    return bool(d1.CompleteRebuildDocument() if full else d1.RebuildDocument())


@tool
def view_settings(view: int, hidden_lines: bool | None = None, hidden_lines_visible: bool | None = None,
                  center_lines: bool | None = None, break_lines_visible: bool | None = None,
                  visible_lines_style: int | None = None, hidden_lines_style: int | None = None,
                  section_same_hatch: bool | None = None, projection_link: bool | None = None,
                  exploded: bool | None = None, unfold: bool | None = None, link_dimensions_scaling: bool | None = None,
                  scale: float | None = None, angle: float | None = None, name: str | None = None) -> dict:
    """Appearance of an associative (3D-derived) view: hidden_lines (compute them) + hidden_lines_visible (show),
    center_lines (axes/centre marks), break lines, line styles (ints from draw_2d styles), exploded (assembly
    exploded state), unfold (sheet-metal flat pattern), scale/angle/name. Returns the current values."""
    av = cast(core.find_view(doc2d(), view), "IAssociationView")
    for attr, val in (("HiddenLines", hidden_lines), ("HiddenLinesVisible", hidden_lines_visible),
                      ("CenterLinesVisible", center_lines), ("BreakLinesVisible", break_lines_visible),
                      ("VisibleLinesStyle", visible_lines_style), ("HiddenLinesStyle", hidden_lines_style),
                      ("SameHatch", section_same_hatch), ("ProjectionLink", projection_link),
                      ("ExplodedView", exploded), ("Unfold", unfold),
                      ("DimensionLayoutScaling", link_dimensions_scaling), ("Scale", scale), ("Angle", angle),
                      ("Name", name)):
        if val is not None:
            setattr(av, attr, val)
    av.Update()
    return {a: getattr(av, a) for a in ("HiddenLines", "HiddenLinesVisible", "CenterLinesVisible",
                                         "BreakLinesVisible", "ProjectionLink", "ExplodedView", "Scale", "Name")}


@tool
def view_break(view: int, breaks: list, clear: bool = True, visible: bool = True) -> dict:
    """Break a view (разрыв вида). breaks = list of {x1,y1,x2,y2}: two points in the VIEW's local coordinates lying
    on the two boundaries of one break; the shift direction (angle) is taken from point 1 to point 2, so for a vertical
    gap use the same x and different y. Later breaks must be parallel/perpendicular to the first. Optional per break:
    angle (override). clear=True removes existing breaks first. Returns the number of accepted breaks."""
    v = core.find_view(doc2d(), view)
    bp = cast(v, "IBreakViewParam")
    if clear:
        bp.DeleteAllBreakLines()
    import math
    for br in breaks:
        ang = br.get("angle")
        if ang is None:
            ang = math.degrees(math.atan2(br["y2"] - br["y1"], br["x2"] - br["x1"])) % 180
        bp.AddBreakLine(br["x1"], br["y1"], br["x2"], br["y2"], ang)
    bp.BreaksVisible = visible
    v.Update()  # returns False although the breaks are applied
    return {"breaks": int(bp.BreaksCount)}


@tool
def view_local(view: int, contour: str) -> bool:
    """Local view / local section (местный вид/разрез): the view is limited to a closed contour (handle of a closed
    curve drawn in that view, e.g. a spline or polyline from draw_2d)."""
    av = cast(core.find_view(doc2d(), view), "IAssociationView")
    return bool(av.CreateLocalView(obj_of(contour)))


_LYT = {"graphic": 5, "stamp": 4, "text": 6, "spec": 7}


@tool
def layout_styles_list(kind: str = "graphic", library: str = "GRAPHIC.LYT", contains: str | None = None) -> list:
    """List frame/title-block styles of a layout library with their numbers. kind: graphic (frames+stamps for drawings,
    use the id as layout_style in sheet_configure) | stamp | text | spec. library: file in KOMPAS/Sys
    (GRAPHIC.LYT, SPDS_GR.LYT for construction, ...). contains: filter by name, e.g. 'Чертеж констр'."""
    path = library if os.path.isabs(library) else os.path.join(os.path.dirname(core.kompas_bin()), "Sys", library)
    st = app7().LibraryStyles(path, _LYT[kind])
    out = []
    for i in range(st.Count):
        it = st.Item(i)
        if contains and contains.lower() not in it.Name.lower():
            continue
        out.append({"id": int(it.LibraryStyleId), "name": it.Name.strip()})
    return out


@tool
def zoom_region(x1: float, y1: float, x2: float, y2: float) -> str:
    """Zoom the active document window to a rectangle in document coordinates (mm), e.g. to inspect the title block."""
    active_doc().DocumentFrames.Item(0).Zoom(x1, y1, x2, y2)
    return "ok"


@tool
def view_elements(view: int, dimensions: bool | None = None, designations: bool | None = None,
                  axes: bool | None = None, centre_marks: bool | None = None, circular_centres: bool | None = None,
                  linear_centres: bool | None = None, bases: bool | None = None, leaders: bool | None = None,
                  brand_leaders: bool | None = None, tolerances: bool | None = None, roughs: bool | None = None,
                  all_objects: bool | None = None, all_designations: bool | None = None) -> dict:
    """Which elements of the 3D MODEL are projected into an associative view: dimensions (the model's 3D dimensions,
    associative - they update with the model), designations (roughness/bases/tolerances/leaders/texts of the model),
    plus auto-created axes and centre marks. Pass True/False to switch; returns the current state."""
    av = cast(core.find_view(doc2d(), view), "IAssociationView")
    el = cast(av, "IAssociationViewElements")
    m = {"ProjectDimensions": dimensions, "ProjectAllDesignations": all_designations,
         "ProjectBases": bases, "ProjectLeaders": leaders, "ProjectBrandLeaders": brand_leaders,
         "ProjectAxis": axes, "CreateAxis": axes, "CreateCentresMarkers": centre_marks,
         "CreateCircularCentres": circular_centres, "CreateLinearCentres": linear_centres,
         "ProjectAllObjects": all_objects}
    if designations is not None:
        m["ProjectAllDesignations"] = designations
    for k, v in m.items():
        if v is not None:
            try:
                setattr(el, k, v)
            except Exception:
                pass
    av.Update()
    out = {}
    for k in ("ProjectDimensions", "ProjectAllDesignations", "ProjectBases", "ProjectLeaders", "ProjectAxis",
              "CreateAxis", "CreateCentresMarkers", "CreateCircularCentres", "CreateLinearCentres", "ProjectAllObjects"):
        try:
            out[k] = getattr(el, k)
        except Exception:
            pass
    return out


@tool
def library_list() -> list:
    """Installed KOMPAS libraries (applications: standard parts, fasteners, ...) by group, read-only. Running
    library commands is not exposed because they open interactive dialogs."""
    lm = app7().LibraryManager
    out = []
    for grp in ("DocumentsLibraries", "ModelsLibraries", "FragmentsLibraries", "ProceduresLibraries"):
        try:
            libs = getattr(lm, grp)
            for i in range(libs.Count):
                l = libs.Item(i)
                out.append({"group": grp, "name": l.Name, "path": l.PathName, "enabled": bool(l.Enable)})
        except Exception as e:
            out.append({"group": grp, "error": core.fmt_err(e)})
    return out
