"""2D drawing primitives, dimensions, annotations, and object queries/editing (drawing, fragment, 3D sketch)."""
from __future__ import annotations
from typing import Any
import math
import os
from . import core
from .core import H, cast, conv_out, obj_of, dc, sc, apply, done, enum_value, fmt_err
from .reg import tool


LINE_STYLES = {"main": 1, "thin": 2, "axis": 3, "dashed": 4, "hidden": 4, "break": 5, "construction": 6,
               "thick": 7, "dash2dots": 8, "dashed_main": 9, "dashdot_main": 10, "hatch_thin": 11,
               "invisible": 0}


def _style(v):
    """Curve style: int, shorthand ('main','thin','axis','dashed','break','construction','thick','dash2dots',...)
    or ksCurveStyleEnum member ('ksCSThin')."""
    if isinstance(v, str) and v.lower() in LINE_STYLES:
        return LINE_STYLES[v.lower()]
    return enum_value(v)


def _set_layer(o, item: dict):
    if "layer" in item:
        o.LayerNumber = int(item["layer"])
        o.Update()   # returns False but the move to the layer is applied


def _ext(o, item: dict):
    """Common extras: style, layer, iface-qualified props."""
    if "style" in item:
        if hasattr(o, "Style"):  # never auto-cast: objects like axis lines have a fixed style
            o.Style = _style(item["style"])
    apply(o, item.get("props"))


def _text_set(txt, s: str, height=None, font=None, bold=None, italic=None):
    """Fill an IText with a string (multi-line via \\n) and optionally set font parameters."""
    txt.Str = s
    if height or font or bold is not None or italic is not None:
        for i in range(txt.Count):
            line = txt.TextLine(i)
            for j in range(line.Count):
                f = cast(line.TextItem(j), "ITextFont")
                if height:
                    f.Height = height
                if font:
                    f.FontName = font
                if bold is not None:
                    f.Bold = bold
                if italic is not None:
                    f.Italic = italic
                line.TextItem(j).Update()


# =========================================================================== primitives
def _line(c, it):
    o = c.LineSegments.Add()
    o.X1, o.Y1, o.X2, o.Y2 = it["x1"], it["y1"], it["x2"], it["y2"]
    _ext(o, it); return o


def _circle(c, it):
    o = c.Circles.Add()
    o.Xc, o.Yc, o.Radius = it["xc"], it["yc"], it["r"] if "r" in it else it["radius"]
    _ext(o, it); return o


def _arc(c, it):
    o = c.Arcs.Add()
    o.Xc, o.Yc, o.Radius = it["xc"], it["yc"], it.get("r", it.get("radius"))
    o.Direction = not it.get("ccw", True)   # IArc.Direction=True means CLOCKWISE (verified on screen)
    o.Angle1, o.Angle2 = it["angle1"], it["angle2"]
    _ext(o, it); return o


def _rect(c, it):
    o = c.Rectangles.Add()
    o.X, o.Y, o.Width, o.Height = it["x"], it["y"], it["width"], it["height"]
    o.Angle = it.get("angle", 0)
    _ext(o, it); return o


def _polyline(c, it):
    o = c.PolyLines2D.Add()
    for i, (x, y) in enumerate(it["points"]):
        o.AddPoint(i, x, y)
    o.Closed = bool(it.get("closed", False))
    _ext(o, it); return o


def _ellipse(c, it):
    o = c.Ellipses.Add()
    o.Xc, o.Yc, o.SemiAxisA, o.SemiAxisB = it["xc"], it["yc"], it["a"], it["b"]
    o.Angle = it.get("angle", 0)
    _ext(o, it); return o


def _point(c, it):
    o = c.Points.Add()
    o.X, o.Y = it["x"], it["y"]
    _ext(o, it); return o


def _polygon(c, it):
    o = c.RegularPolygons.Add()
    o.Xc, o.Yc, o.Radius, o.Count = it["xc"], it["yc"], it["radius"], it["count"]
    o.Angle = it.get("angle", 0)
    o.Describe = it.get("circumscribed", False)
    _ext(o, it); return o


def _bezier(c, it):
    """Smooth spline through points (Catmull-Rom tangents -> Bezier handles). points:[[x,y],...], closed,
    optional handles:[[xl,yl,xr,yr],...] per point to override the automatic ones, smooth=1.0 (tangent scale)."""
    o = c.Beziers.Add()
    pts = it["points"]
    n = len(pts)
    k = float(it.get("smooth", 1.0)) / 6.0
    for i, (x, y) in enumerate(pts):
        if it.get("handles") and it["handles"][i]:
            xl, yl, xr, yr = it["handles"][i]
        else:
            px, py = pts[i - 1] if i > 0 else (x, y)
            nx, ny = pts[i + 1] if i < n - 1 else (x, y)
            tx, ty = (nx - px) * k, (ny - py) * k
            if i == 0: tx, ty = (nx - x) * k * 2, (ny - y) * k * 2
            if i == n - 1: tx, ty = (x - px) * k * 2, (y - py) * k * 2
            xl, yl, xr, yr = x - tx, y - ty, x + tx, y + ty
        o.AddPoint(i, x, y, xl, yl, xr, yr)
    o.Closed = bool(it.get("closed", False))
    _ext(o, it); return o


def _text(c, it):
    o = c.DrawingTexts.Add()
    o.X, o.Y = it["x"], it["y"]
    if "angle" in it:
        o.Angle = it["angle"]
    if "hformat" in it:
        o.HFormat = enum_value(it["hformat"])
    t = cast(o, "IText")
    _text_set(t, it["text"], it.get("height"), it.get("font"), it.get("bold"), it.get("italic"))
    o.Update()
    _ext(o, it); return o


def _axis(c, it):
    o = cast(c, "ISymbols2DContainer").AxisLines.Add()
    o.X1, o.Y1, o.X2, o.Y2 = it["x1"], it["y1"], it["x2"], it["y2"]
    _ext(o, it); return o


def _hatch(c, it):
    """Hatch a closed region. region: list of [x,y] polygon points, or objects: list of handles of closed curves.
    pattern: style number (ksHatchStyle 0=steel/metal 45deg, ...), step, angle."""
    h = c.Hatches.Add()
    p = cast(h, "IHatchParam")
    if "pattern" in it: p.Style = enum_value(it["pattern"])
    if "step" in it: p.Step = it["step"]
    if "angle" in it: p.HatchAngle = it["angle"]
    if "color" in it: p.HatchColor = it["color"]
    b = cast(h, "IBoundariesObject")
    if "objects" in it:
        b.AddBoundaries(tuple(obj_of(r) for r in it["objects"]), False)
    else:
        poly = c.PolyLines2D.Add()
        for i, (x, y) in enumerate(it["region"]):
            poly.AddPoint(i, x, y)
        poly.Closed = True
        poly.Update()
        # keep_outline=True (default): the outline stays as a visible polyline and the hatch is bound to it;
        # False: the hatch consumes it and becomes a "free" hatch with an internal contour.
        b.AddBoundaries((poly,), not it.get("keep_outline", True))
    return h


SHAPES = {"line": _line, "circle": _circle, "arc": _arc, "rect": _rect, "rectangle": _rect, "polyline": _polyline,
          "ellipse": _ellipse, "point": _point, "polygon": _polygon, "bezier": _bezier, "spline": _bezier,
          "text": _text, "axis": _axis, "hatch": _hatch}


@tool
def draw_2d(shapes: list, view: int | None = None) -> list:
    """Draw 2D geometry in the current view of the active drawing/fragment (or in the 3D sketch being edited).
    shapes: list of dicts with 'type' and parameters. Optional per-shape: style (curve style number / enum,
    1=main, 2=thin, 3=dash-dot axis ...), layer, props{} (any extra COM properties).
      line     {x1,y1,x2,y2}
      circle   {xc,yc,r}
      arc      {xc,yc,r,angle1,angle2,ccw=true}      (degrees, counter-clockwise from angle1 to angle2)
      rect     {x,y,width,height,angle=0}
      polyline {points:[[x,y],...],closed=false}
      ellipse  {xc,yc,a,b,angle=0}
      polygon  {xc,yc,radius,count,angle=0,circumscribed=false}
      bezier   {points:[[x,y],...],closed=false}
      point    {x,y}
      axis     {x1,y1,x2,y2}                           (centre/axis line)
      text     {x,y,text,height=5,angle=0,font,bold,italic,hformat}   ('\\n' = new paragraph)
      hatch    {objects:['@h1',...] (closed curves to hatch - preferred, hatch stays bound to them) |
                region:[[x,y],...] (+keep_outline=true: draws the outline too), pattern, step, angle}
    view: view number to draw into (default = current view). Coordinates are in that view's own coordinate system
    (view 0 = system view = sheet coordinates; other views are offset/scaled by their x,y,scale). Returns handles."""
    c = dc(view)
    out = []
    for i, it in enumerate(shapes):
        try:
            t = it["type"].lower()
            o = SHAPES[t](c, it)
            rec = {"i": i, "type": t, **done(o)}
            _set_layer(o, it)   # must come after the first Update(), otherwise the object stays on the current layer
            out.append(rec)
        except Exception as e:
            out.append({"i": i, "type": it.get("type"), "error": fmt_err(e)})
    return out


# =========================================================================== dimensions & symbols
def _dim_common(o, it):
    """Dimension text/params: text{prefix,suffix,nominal,tolerance_hi,tolerance_lo,below}, params{} on IDimensionParams."""
    t = it.get("text")
    if t:
        d = cast(o, "IDimensionText")
        esc = lambda v: str(v).replace("~", "~~")  # '~' is a KOMPAS text escape character
        o.Update()  # text lines of a new dimension exist only after the first Update
        d = cast(o, "IDimensionText")
        if "tolerance" in t or "fit" in t:   # fit/tolerance class, e.g. "H7", "g6", "H7/g6"
            d.ToleranceOn = True
            d.Tolerance = t.get("tolerance", t.get("fit"))
            o.Update()   # setting a fit regenerates the text lines: prefix/suffix must be written afterwards
            d = cast(o, "IDimensionText")
        if "prefix" in t: d.Prefix.Str = esc(t["prefix"])
        if "suffix" in t: d.Suffix.Str = esc(t["suffix"])
        if "unit" in t: d.Unit.Str = esc(t["unit"])
        if "nominal" in t:
            d.AutoNominalValue = False
            d.NominalValue = float(t["nominal"])
        if "hi" in t or "lo" in t:
            d.ToleranceOn = True
            d.DeviationOn = True
            d.InitDeviations(t.get("hi", 0), t.get("lo", 0))
        if "below" in t: d.TextUnder.Str = esc(t["below"])
        if "sign" in t: d.Sign = enum_value(t["sign"])
        if "rectangle" in t: d.Rectangle = t["rectangle"]
        if "underline" in t: d.Underline = t["underline"]
        if "accuracy" in t: d.AccuracyDecimalsCount = int(t["accuracy"])
    if it.get("params"):
        apply(cast(o, "IDimensionParams"), it["params"])
    _ext(o, it)


def _d_linear(s, it):
    o = s.LineDimensions.Add()
    o.X1, o.Y1, o.X2, o.Y2 = it["x1"], it["y1"], it["x2"], it["y2"]
    o.X3, o.Y3 = it["x3"], it["y3"]  # point the dimension line passes through
    o.Orientation = enum_value("ksLineDimensionOrientationEnum." + {
        "parallel": "ksLinDParallel", "horizontal": "ksLinDHorizontal", "vertical": "ksLinDVertical"
    }[it.get("orientation", "parallel")])
    _dim_common(o, it); return o


def _d_radial(s, it):
    o = s.RadialDimensions.Add()
    o.Xc, o.Yc, o.Radius, o.Angle = it["xc"], it["yc"], it["r"], it.get("angle", 45)
    o.DimensionType = it.get("shelf", False)
    _dim_common(o, it); return o


def _d_diam(s, it):
    o = s.DiametralDimensions.Add()
    o.Xc, o.Yc, o.Radius, o.Angle = it["xc"], it["yc"], it["r"], it.get("angle", 45)
    o.DimensionType = it.get("shelf", False)
    _dim_common(o, it); return o


def _d_angle(s, it):
    """Angular dimension of the sector xc,yc,angle1->angle2 (counter-clockwise, degrees). The API measures between
    lines, so the dimension type (min/max/reflex) is chosen by reading the value back."""
    import math
    xc, yc, r = it["xc"], it["yc"], it["r"]
    a1, a2 = it["angle1"], it["angle2"]
    sweep = (a2 - a1) % 360 or 360
    P = lambda a, rr: (xc + rr * math.cos(math.radians(a)), yc + rr * math.sin(math.radians(a)))
    first = 0 if sweep <= 90 else (1 if sweep <= 180 else 2)
    last = None
    for tp in [first] + [x for x in (0, 1, 2) if x != first]:
        # a fresh object per attempt: re-Update() of one object with a changed type gives garbage values
        o = s.AngleDimensions.Add(enum_value("DrawingObjectTypeEnum.ksDrADimension"))
        o.Xc, o.Yc = xc, yc
        o.X1, o.Y1 = P(a1, r)        # points on the sides: extension lines start here
        o.X2, o.Y2 = P(a2, r)
        o.X3, o.Y3 = P(a1 + sweep / 2, r + 10)  # the dimension arc passes through this point
        o.DimensionType = tp
        o.Update()
        last = cast(o, "IDimensionText").NominalValue
        if abs(last - sweep) < 0.01:
            break
        if not o.Delete():
            raise RuntimeError("failed to delete a rejected angular dimension attempt")
        o = None
    if o is None:
        raise RuntimeError(f"cannot build angular dimension of {sweep} deg (last value {last})")
    _dim_common(o, it); return o


def _d_arc(s, it):
    """Arc length dimension: {xc,yc,r,angle1,angle2 (ccw sector), offset=10, kind:0 length|1 chord...}"""
    xc, yc, r, a1, a2 = it["xc"], it["yc"], it["r"], it["angle1"], it["angle2"]
    sweep = (a2 - a1) % 360 or 360
    P = lambda a, rr: (xc + rr * math.cos(math.radians(a)), yc + rr * math.sin(math.radians(a)))
    o = s.ArcDimensions.Add()
    o.Xc, o.Yc = xc, yc
    o.X1, o.Y1 = P(a1, r)
    o.X2, o.Y2 = P(a2, r)
    o.X3, o.Y3 = P(a1 + sweep / 2, r + it.get("offset", 10))
    o.Direction = False
    if "kind" in it: o.DimensionType = it["kind"]
    _dim_common(o, it); return o


def _d_height(s, it):
    """Level mark (height dimension): {x,y (zero level point), x1,y1 (measured point), x2,y2 (shelf end), kind:0|1|2}"""
    o = s.HeightDimensions.Add()
    o.X, o.Y = it["x"], it["y"]
    o.X1, o.Y1 = it["x1"], it["y1"]
    o.X2, o.Y2 = it.get("x2", it["x1"] + 15), it.get("y2", it["y1"])
    if "kind" in it: o.DimensionType = it["kind"]
    _dim_common(o, it); return o


def _d_break_linear(s, it):
    """Linear dimension of a truncated (broken) object: {x1,y1,x2,y2,x3,y3, value} - the size is NOT measured
    automatically (the object is shown broken), `value` is the real size (default: distance between the points).
    Alternatively base:'@line' takes the points from a line segment."""
    o = s.BreakLineDimensions.Add()
    if "base" in it:
        o.BaseObject = obj_of(it["base"])
        ln = obj_of(it["base"])
        default = ln.Length
    else:
        o.X1, o.Y1, o.X2, o.Y2 = it["x1"], it["y1"], it["x2"], it["y2"]
        default = math.hypot(it["x2"] - it["x1"], it["y2"] - it["y1"])
    o.X3, o.Y3 = it["x3"], it["y3"]
    o.Update()
    d = cast(o, "IDimensionText")
    d.AutoNominalValue = False
    d.NominalValue = float(it.get("value", default))
    _dim_common(o, it); return o


def _d_break_radial(s, it):
    """Radius dimension with a broken line: {xc,yc,r,angle=45,break_length}"""
    o = s.BreakRadialDimensions.Add()
    o.Xc, o.Yc, o.Radius, o.Angle = it["xc"], it["yc"], it["r"], it.get("angle", 45)
    if "break_length" in it: o.BreakLength = it["break_length"]
    _dim_common(o, it); return o


def _ccentre(s, it):
    """Centre marks of holes on a circle: base = handles of the circles (>=2). {base:[...], closed, with_center}"""
    o = s.CircularsCentries.Add(tuple(obj_of(b) for b in it["base"]), it.get("auto", False), it.get("closed", True),
                                it.get("with_center", True))
    return o


def _lcentre(s, it):
    """Centre marks of a row of holes: {base:[circle handles], axis_angle=0, turn_angle=0, breaks:false}"""
    o = s.LinearsCentries.Add(tuple(obj_of(b) for b in it["base"]), it.get("auto", False), it.get("breaks", False),
                              it.get("axis_angle", 0), it.get("turn_angle", 0))
    return o


def _wave(s, it):
    """Wavy break line: {x1,y1,x2,y2, half_waves, amplitude}"""
    o = s.WaveLines.Add()
    o.X1, o.Y1, o.X2, o.Y2 = it["x1"], it["y1"], it["x2"], it["y2"]
    if "half_waves" in it: o.HalfWavesCount = it["half_waves"]
    if "amplitude" in it:
        o.AutoWavesAmplitude = False
        o.SetWavesAmplitude(False, it["amplitude"])
    _ext(o, it); return o


def _broken(s, it):
    """Zig-zag break line: {x1,y1,x2,y2, breaks=1, amplitude}"""
    o = s.BrokenLines.Add()
    o.X1, o.Y1, o.X2, o.Y2 = it["x1"], it["y1"], it["x2"], it["y2"]
    if "breaks" in it: o.BreaksCount = it["breaks"]
    if "amplitude" in it:
        o.AutoBreakAmplitude = False
        o.BreakAmplitude = it["amplitude"]
    _ext(o, it); return o


def _rough(s, it):
    o = s.Roughs.Add()
    o.BranchX0, o.BranchY0 = it["x"], it["y"]
    if "shelf_x" in it: o.ShelfX = it["shelf_x"]
    if "shelf_y" in it: o.ShelfY = it["shelf_y"]
    if "base" in it: o.BaseObject = obj_of(it["base"])
    p = cast(o, "IRoughParams")
    if "sign" in it: p.SignType = enum_value(it["sign"])   # ksRoughSignEnum: ksNoProcess/ksRemoveLayer/ksNoRemoveLayer
    if "value" in it: p.RoughParamText.Str = str(it["value"])  # e.g. "Ra 3.2"
    if "process" in it: p.ProcessText.Str = it["process"]
    if "base_length" in it: p.BaseLengthText.Str = it["base_length"]
    if "trend" in it: p.TrendText.Str = it["trend"]
    if "all_around" in it: p.ProcessingByContour = it["all_around"]
    _ext(o, it); return o


def _leader(s, it):
    """Leader line / callout. points: [tip, (bend points...), shelf]: the arrow points at the FIRST point,
    the shelf with the text starts at the LAST point. 2 points = straight leader."""
    kind = {"leader": "ksDrLeader", "position": "ksDrPosLeader", "brand": "ksDrBrandLeader",
            "marker": "ksDrMarkerLeader", "change": "ksDrChangeLeader"}[it.get("kind", "leader")]
    o = s.Leaders.Add(enum_value("DrawingObjectTypeEnum." + kind))
    kd = it.get("kind", "leader")
    br = cast(o, "IBranchs")
    pts = it["points"]
    br.X0, br.Y0 = pts[-1]
    path = list(reversed(pts[:-1]))  # from the shelf towards the arrow tip
    if len(path) == 1:
        br.AddBranchByPoint(0, path[0][0], path[0][1])
    else:
        br.AddBranch(0, tuple(c for p in path for c in p))
    txt, under = it.get("text"), it.get("text_under")
    if kd == "leader":
        l = cast(o, "ILeader")
        if txt: l.TextOnShelf.Str = txt
        if under: l.TextUnderShelf.Str = under
        if "sign" in it: l.SignType = enum_value(it["sign"])
        if "shelf_direction" in it: l.ShelfDirection = enum_value(it["shelf_direction"])
    elif kd == "position":   # position (item number) leader: text = number, text_under = under the number
        pl = cast(o, "IPositionLeader")
        if txt: pl.Positions.Str = str(txt)
        if under: pl.UnderPositionText.Str = under
        if "shelf_direction" in it: pl.ShelfDirection = enum_value(it["shelf_direction"])
    elif kd in ("brand", "marker"):
        ml = cast(o, "IBrandLeader" if kd == "brand" else "IMarkLeader")
        if txt: ml.Designation.Str = txt
        if "text_on_branch" in it: ml.TextOnBranch.Str = it["text_on_branch"]
        if under: ml.TextUnderBranch.Str = under
    elif kd == "change":
        cl = cast(o, "IChangeLeader")
        if txt: cl.Designation.Str = txt
    if "arrow" in it: cast(o, "IBaseLeader").ArrowType = enum_value(it["arrow"])
    _ext(o, it); return o


def _base(s, it):
    o = s.Bases.Add()
    o.X0, o.Y0 = it["x"], it["y"]
    o.BranchX, o.BranchY = it["branch_x"], it["branch_y"]
    o.Text.Str = it.get("text", "A")
    if "triangle_filled" in it: o.DrawType = it["triangle_filled"]
    if "base" in it: o.BaseObject = obj_of(it["base"])
    _ext(o, it); return o


# Sign = symbol number in SDK/NumbSymb.frw (the special-symbol table), verified visually
TOL_SIGNS = {
    "straightness": 16, "flatness": 17, "roundness": 22, "cylindricity": 23,
    "profile_section": 18,          # profile of longitudinal section (two lines)
    "parallelism": 24, "perpendicularity": 25, "angularity": 10,
    "position": 27, "concentricity": 26, "symmetry": 19,
    "runout": 28, "radial_runout": 28, "face_runout": 28,            # single arrow
    "total_runout": 29, "total_radial_runout": 29, "total_face_runout": 29,   # double arrow
    "profile_line": 20, "profile_surface": 21,
}


def _tolerance(s, it):
    """Geometric tolerance frame. {x,y (frame anchor), tip:[x,y] (arrow end), sign:'perpendicularity'|int,
    value:'0.05', prefix:'diameter'|'radius'|none, suffix:'M'|'S'|'P', bases:['A','B'], base_suffix:[...]}"""
    o = s.Tolerances.Add()
    br = cast(o, "IBranchs")
    br.X0, br.Y0 = it["x"], it["y"]
    if "tip" in it:
        br.AddBranchByPoint(0, it["tip"][0], it["tip"][1])
    tp = cast(o, "IToleranceParam")
    sg = it.get("sign", "perpendicularity")
    tp.Sign = TOL_SIGNS[sg] if isinstance(sg, str) else int(sg)
    tp.Value = str(it.get("value", "0.05"))
    pre = {"diameter": 2, "radius": 1, "t": 3, "t2": 4}.get(str(it.get("prefix", "")).lower(), 0)
    tp.PrefixSign = pre
    suf = {"m": 1, "s": 2, "p": 3}.get(str(it.get("suffix", "")).lower(), 0)
    tp.SuffixSign = suf
    bases = it.get("bases", [])
    if len(bases) > 0: tp.BaseValue1.Str = bases[0]
    if len(bases) > 1: tp.BaseValue2.Str = bases[1]
    _ext(o, it); return o


def _cutline(s, it):
    o = s.CutLines.Add()
    if "points" in it:
        o.Points = tuple(c for p in it["points"] for c in p)
    else:
        o.Points = (it["x1"], it["y1"], it["x2"], it["y2"])
    o.Text.Str = it.get("text", "A")
    if "arrow_side" in it: o.ArrowPos = it["arrow_side"]
    _ext(o, it); return o


def _viewptr(s, it):
    o = s.ViewPointers.Add()
    o.X1, o.Y1, o.X2, o.Y2 = it["x1"], it["y1"], it["x2"], it["y2"]
    o.Text.Str = it.get("text", "A")
    _ext(o, it); return o


def _centre(s, it):
    o = s.CentreMarkers.Add()
    if "base" in it:
        o.BaseObject = obj_of(it["base"])
    else:
        o.X, o.Y = it["x"], it["y"]
    _ext(o, it); return o


def _fill_table(o, cells):
    o.Update()  # cell texts set before the first Update() are lost
    tb = cast(o, "ITable")
    for r, row in enumerate(cells):
        for c, txt in enumerate(row):
            if txt is None or txt == "":
                continue
            cast(tb.Cell(r, c).Text, "IText").Str = str(txt)


def _table(s, it):
    """Table on the drawing: {x,y,rows,cols,row_height,col_width, cells:[[r0c0,r0c1,...],[...]]}.
    rows/cols are taken from 'cells' when given."""
    cells = it.get("cells")
    rows = len(cells) if cells else it.get("rows", 3)
    cols = max(len(r) for r in cells) if cells else it.get("cols", 3)
    o = s.DrawingTables.Add(rows, cols, it.get("row_height", 8), it.get("col_width", 30),
                            enum_value(it.get("title", 0)))
    o.X, o.Y = it["x"], it["y"]
    if cells:
        _fill_table(o, cells)
    _ext(o, it); return o


def _remote(s, it):
    """Remote element (выносной элемент) frame: {xc,yc,radius, shelf_x,shelf_y, text:'I', form:'ksCFCircle'..}.
    Use its handle as marker in view_add_derived(kind='remote')."""
    o = s.RemoteElements.Add()
    o.Xc, o.Yc, o.Radius = it["xc"], it["yc"], it["radius"]
    if "shelf_x" in it: o.ShelfX, o.ShelfY = it["shelf_x"], it["shelf_y"]
    if "text" in it: o.TextUp.Str = it["text"]
    if "form" in it: o.Form = enum_value(it["form"])
    _ext(o, it); return o


ASSOCIABLE = {"dim_break_linear", "dim_break_radial", "dim_linear", "dim_radial", "dim_diametral", "dim_angular", "dim_arc", "dim_height", "rough",
              "leader", "base", "tolerance", "centre_marker"}

SYMBOLS = {"dim_linear": _d_linear, "dim_radial": _d_radial, "dim_diametral": _d_diam, "dim_angular": _d_angle,
           "dim_arc": _d_arc, "dim_height": _d_height, "rough": _rough, "leader": _leader, "base": _base,
           "tolerance": _tolerance, "cutline": _cutline, "view_pointer": _viewptr, "centre_marker": _centre,
           "wave_line": _wave, "broken_line": _broken, "dim_break_linear": _d_break_linear,
           "dim_break_radial": _d_break_radial, "linear_centre": _lcentre, "remote": _remote, "circular_centre": _ccentre, "table": _table}


@tool
def annotate_2d(items: list, view: int | None = None, associate: bool = True) -> list:
    """Create dimensions and annotations in the current view. items: list of dicts with 'type':
      dim_linear     {x1,y1,x2,y2 (measured points), x3,y3 (a point on the dimension line), orientation=parallel|horizontal|vertical}
      dim_radial     {xc,yc,r,angle=45}               dim_diametral {xc,yc,r,angle=45}
      dim_angular    {xc,yc,r,angle1,angle2}  (sector ccw from angle1 to angle2, deg; KOMPAS stretches the extension
                      lines towards other geometry lying on the same line, e.g. an axis through the centre)
      dim_arc / dim_height (set via props)
      rough          {x,y,shelf_x,shelf_y,sign:'ksNoProcessingType'|'ksDeleteMaterial'|'ksWithoutDeleteMaterial',value:'Ra 3.2',process,base_length,trend,all_around}  (base: handle of line to attach)
      leader         {points:[[tipx,tipy],[shelfx,shelfy],...], text, text_under, sign, arrow, kind=leader|position|brand|marker|change}
      base           {x,y,branch_x,branch_y,text:'A'}   datum
      cutline        {x1,y1,x2,y2 | points:[[x,y],...], text:'A', arrow_side:bool}             section line      view_pointer {x1,y1,x2,y2,text}
      dim_arc {xc,yc,r,angle1,angle2,offset}   dim_height {x,y,x1,y1,x2,y2}   dim_break_linear (as dim_linear)   dim_break_radial {xc,yc,r,angle,break_length}
      wave_line {x1,y1,x2,y2,half_waves,amplitude}   broken_line {x1,y1,x2,y2,breaks,amplitude}
      circular_centre/linear_centre {base:[circle handles],...}
      centre_marker  {x,y} | {base:'@h..'}              table {x,y,cells:[[..],[..]] | rows,cols,row_height,col_width}
      tolerance      {x,y,tip:[x,y],sign:name from TOL_SIGNS or NumbSymb.frw number,value,prefix,suffix,bases:['A']}   remote {xc,yc,radius,text}
      circular_centre {base:['@h circle',...]}
    Dimensions accept text{prefix,suffix,unit,nominal,hi,lo,tolerance|fit:'H7',below,sign,accuracy} and params{} for
    IDimensionParams (ArrowType1/2, TextOnLine, ShelfDirection...). Any item takes props{} for extra COM properties
    (use api_describe on the interface). associate=True (default) binds dimensions/symbols to the geometry under their points (they follow later edits).
    Returns handles; dimensions also return the measured 'value'."""
    s = sc(view)
    out = []
    for i, it in enumerate(items):
        try:
            t = it["type"].lower()
            o = SYMBOLS[t](s, it)
            rec = {"i": i, "type": t, **done(o)}
            _set_layer(o, it)
            if associate and it.get("associate", True) and t in ASSOCIABLE:
                try:  # bind the dimension/symbol points to the geometry lying under them (follows later edits)
                    rec["associated"] = bool(cast(o, "IDrawingObject1").Associate())
                except Exception:
                    rec["associated"] = False
            if t.startswith("dim_"):
                try:
                    dt = cast(o, "IDimensionText")
                    rec["value"] = round(dt.NominalValue, 4)
                    if dt.ToleranceOn:
                        rec["tolerance"] = dt.Tolerance
                        rec["deviations"] = [round(dt.HighDeviationValue, 4), round(dt.LowDeviationValue, 4)]
                except Exception: pass
            out.append(rec)
        except Exception as e:
            out.append({"i": i, "type": it.get("type"), "error": fmt_err(e)})
    return out


# =========================================================================== query / edit
_COLL = ["LineSegments", "Circles", "Arcs", "Rectangles", "PolyLines2D", "Ellipses", "Points", "Beziers",
         "DrawingTexts", "Hatches", "RegularPolygons", "MacroObjects", "DrawingContours", "Lines", "Equidistants"]
_SYM = ["LineDimensions", "RadialDimensions", "DiametralDimensions", "AngleDimensions", "ArcDimensions",
        "HeightDimensions", "Roughs", "Leaders", "Bases", "Tolerances", "CutLines", "ViewPointers",
        "CentreMarkers", "AxisLines", "DrawingTables", "WaveLines"]
_GEOM_PROPS = ["X1", "Y1", "X2", "Y2", "Xc", "Yc", "Radius", "X", "Y", "Width", "Height", "Angle", "Angle1", "Angle2",
               "SemiAxisA", "SemiAxisB", "X3", "Y3", "Length", "Style", "LayerNumber"]


def _props(o, extra=None):
    d = {}
    for p in _GEOM_PROPS + (extra or []):
        try:
            v = getattr(o, p)
            if isinstance(v, (int, float, str, bool)):
                d[p] = round(v, 6) if isinstance(v, float) else v
        except Exception:
            pass
    return d


@tool
def objects_list(view: int | None = None, kinds: list | None = None, limit: int = 200, with_handles: bool = True) -> list:
    """List drawing objects of a view with their geometry. kinds: subset of collection names, e.g.
    ['LineSegments','Circles','LineDimensions','Roughs'] (default: everything)."""
    out = []
    for coll_names, factory in ((_COLL, dc), (_SYM, sc)):
        c = factory(view)
        for cn in coll_names:
            if kinds and cn not in kinds:
                continue
            try:
                coll = getattr(c, cn)
                n = coll.Count
            except Exception:
                continue
            for i in range(n):
                if len(out) >= limit:
                    return out
                try:
                    o = coll.Item(i)
                    # Item returns IDrawingObject: cast to the concrete interface of the collection
                    o = core.resolve(o, "X1") if cn in ("LineSegments",) else o
                    rec = {"kind": cn, "index": i, **_props(_best(o, cn))}
                    if with_handles:
                        rec["handle"] = conv_out(o)["handle"]
                    out.append(rec)
                except Exception as e:
                    out.append({"kind": cn, "index": i, "error": fmt_err(e)})
    return out


_SINGULAR = {"LineSegments": "ILineSegment", "Circles": "ICircle", "Arcs": "IArc", "Rectangles": "IRectangle",
             "PolyLines2D": "IPolyLine2D", "Ellipses": "IEllipse", "Points": "IPoint", "Beziers": "IBezier",
             "DrawingTexts": "IDrawingText", "Hatches": "IHatch", "RegularPolygons": "IRegularPolygon",
             "MacroObjects": "IMacroObject", "LineDimensions": "ILineDimension",
             "RadialDimensions": "IRadialDimension", "DiametralDimensions": "IDiametralDimension",
             "AngleDimensions": "IAngleDimension", "Roughs": "IRough", "Bases": "IBase", "CutLines": "ICutLine",
             "ViewPointers": "IViewPointer", "CentreMarkers": "ICentreMarker", "AxisLines": "IAxisLine",
             "DrawingTables": "IDrawingTable", "Tolerances": "ITolerance"}


def _best(o, cn):
    n = _SINGULAR.get(cn)
    return cast(o, n) if n else o


@tool
def object_get(handle: str, props: list | None = None) -> dict:
    """Read geometry/properties of a drawing object (default: common geometric properties)."""
    o = obj_of(handle)
    d = _props(o)
    for p in props or []:
        d[p] = conv_out(core.get_member(o, p))
    return d


@tool
def object_set(handle: str, props: dict) -> dict:
    """Modify properties of a drawing object (e.g. {'X2': 50, 'Style': 2}) and Update() it."""
    o = obj_of(handle)
    apply(o, props)
    return done(o)


@tool
def object_delete(handles: list) -> list:
    """Delete drawing objects by handle."""
    return [bool(obj_of(h).Delete()) for h in handles]


@tool
def object_find(x: float, y: float, limit: float = 1.0, view: int | None = None) -> Any:
    """Find the drawing object nearest to (x,y) within 'limit' units in the active drawing."""
    d = core.doc2d()
    d1 = cast(d, "IKompasDocument2D1")
    o = d1.FindObject(x, y, limit, None)
    return conv_out(o)


@tool
def selection_get() -> list:
    """Objects currently selected by the user in the active document."""
    d = core.doc2d()
    sm = cast(d, "IKompasDocument2D1").SelectionManager
    sel = sm.SelectedObjects
    if sel is None:
        return []
    if not isinstance(sel, (list, tuple)):
        sel = [sel]
    return [conv_out(x) for x in sel]


@tool
def table_fill(handle: str, cells: list, start_row: int = 0, start_col: int = 0) -> str:
    """Write text into cells of an existing drawing table (handle from annotate_2d type 'table'). cells = 2D list."""
    obj_of(handle).Update()
    tb = cast(obj_of(handle), "ITable")
    for r, row in enumerate(cells):
        for c, txt in enumerate(row):
            if txt not in (None, ""):
                cast(tb.Cell(start_row + r, start_col + c).Text, "IText").Str = str(txt)
    obj_of(handle).Update()
    return "ok"


def _cstyles():
    return cast(core.active_doc(), "IStylesManager").CurvesStyles


@tool
def line_styles_list() -> list:
    """User-defined line styles of the active document (built-in styles are the shorthands main/thin/axis/dashed/
    break/construction/thick/dash2dots... or ints 1..). Use an 'ApiStyleId' as 'style' in draw_2d."""
    cs = _cstyles()
    out = []
    for i in range(cs.Count):
        s = cast(cs.Item(i), "ICurveStyle")
        out.append({"id": int(s.ApiStyleId), "name": s.Name, "color": int(s.Color), "width_mm": round(s.PaperWidth / 1000.0, 3)})
    return out


@tool
def line_style_create(name: str, width: float = 0.5, color: int = 0, pattern: list | None = None) -> dict:
    """Create a custom line style: width in mm on paper, color as 0xBBGGRR int, pattern = [[visible, gap], ...] dash
    lengths in mm (omit for a solid line). Returns {id}: use it as 'style' in draw_2d / object_set."""
    s = cast(_cstyles().Add(), "ICurveStyle")
    s.Name = name
    s.PaperWidth = width
    s.Color = color
    if pattern:
        s.CurveStyleType = 1   # ksCSTBrokenLine: required, otherwise patterns are ignored
        s.ClearPatterns()
        for vis, gap in pattern:
            s.AddPattern(vis, gap)
    s.Update()
    return {"id": int(s.ApiStyleId), "name": name}


@tool
def object_associate(handle: str) -> bool:
    """Bind a dimension / designation to the geometry lying under its points (associativity), like the 'Associate' flag."""
    return bool(cast(obj_of(handle), "IDrawingObject1").Associate())


CONSTRAINTS = {"fixed_point": 1, "point_on_curve": 2, "horizontal": 3, "vertical": 4, "parallel": 5,
               "perpendicular": 6, "equal_length": 7, "equal_radius": 8, "h_align_points": 9, "v_align_points": 10,
               "merge_points": 11, "tangent": 15, "symmetry": 16, "collinear": 17, "fixed_angle": 18,
               "fixed_length": 19, "point_on_middle": 20, "concentric": 22}


@tool
def constraint_add(handle: str, kind: str, partner: str | None = None, index: int = 0, partner_index: int = 0,
                   value: float | None = None) -> dict:
    """Add a parametric constraint to a 2D object: kind = horizontal|vertical|parallel|perpendicular|equal_length|
    equal_radius|tangent|collinear|concentric|merge_points|fixed_point|point_on_curve|symmetry|fixed_angle|
    fixed_length|... partner = second object handle for binary constraints; index/partner_index = point numbers
    (0 = whole object); value for dimensional ones. Rebuild the document (doc_rebuild) to apply."""
    o = obj_of(handle)
    c = cast(o, "IDrawingObject1").NewConstraint()
    c.ConstraintType = CONSTRAINTS[kind] if kind in CONSTRAINTS else enum_value(kind)
    c.Index = index
    if partner is not None:
        c.Partner = obj_of(partner)
        c.PartnerIndex = partner_index
    if value is not None:
        c.Value = value
    ok = c.Create()
    return {"created": bool(ok), "valid": bool(c.Valid)}


@tool
def constraints_list(handle: str) -> list:
    """Constraints of a 2D object (type, point index, partner index, value)."""
    cs = cast(obj_of(handle), "IDrawingObject1").Constraints or []
    out = []
    for c in cs:
        c = cast(c, "IParametriticConstraint")
        out.append({"type": int(c.ConstraintType), "index": int(c.Index), "partner_index": int(c.PartnerIndex),
                    "value": c.Value, "valid": bool(c.Valid)})
    return out


@tool
def insert_fragment(path: str, x: float, y: float, angle: float = 0, scale: float = 1.0, mirror: bool = False,
                    view: int | None = None, as_link: bool = True) -> dict:
    """Insert a KOMPAS fragment (.frw) into the current view at (x,y). as_link=True inserts it as an external link
    (updates with the file), False embeds the geometry. Returns the insertion object."""
    d = core.active_doc()
    mgr = cast(d, "IInsertionsManager")
    ftype = 1 if as_link else 0
    try:
        defn = mgr.AddDefinition(ftype, os.path.basename(path), path)
    except Exception:
        defn = mgr.AddDefinition(0, os.path.basename(path), path)
    o = dc(view).InsertionObjects.Add(defn)
    o.SetPlacement(x, y, angle, mirror)
    try:
        frag = cast(o, "IInsertionFragment")
        frag.Scale = scale
    except Exception:
        pass
    return done(o)


@tool
def insert_image(path: str, x: float, y: float, width: float | None = None, height: float | None = None,
                 angle: float = 0, view: int | None = None) -> dict:
    """Insert a raster image (png/jpg/bmp/tif) into the current view; (x,y) = lower-left placement point. width/height in
    mm (aspect is kept if only one is given)."""
    r = dc(view).Rasters.Add()
    r.FileName = path
    r.SetPlacement(x, y, angle, False)
    r.Update()   # source size is known only after the first Update
    sw, sh = r.SourceWidth, r.SourceHeight
    if sw and sh and (width or height):
        r.Scale = (width / sw) if width else (height / sh)   # Width/Height are read-only: scale instead
    return done(r)


def _d1():
    return cast(core.active_doc(), "IKompasDocument2D1")


@tool
def variable_add(name: str, value: float, note: str = "") -> dict:
    """Add a document variable (usable in expressions of dimensions/constraints)."""
    v = _d1().AddVariable(name, value, note)
    if note:
        v.Note = note
    return {"name": v.Name, "value": v.Value}


@tool
def variables_list(external: bool = False) -> list:
    """List variables of the active drawing/fragment."""
    d1 = _d1()
    out = []
    for i in range(d1.VariablesCount(external)):
        v = d1.Variable(external, i)
        out.append({"name": v.Name, "value": v.Value, "expression": getattr(v, "Expression", None), "note": v.Note})
    return out


@tool
def group_create(handles: list, name: str = "", temporary: bool = False) -> dict:
    """Group drawing objects (named, stored group; temporary=True for a temporary one)."""
    g = _d1().DrawingGroups.Add(temporary, name)
    if name:
        g.Name = name
    g.AddObjects(tuple(obj_of(h) for h in handles))
    if not temporary:
        g.Store()
    return {"name": g.Name or name, "objects": int(g.ObjectsCount), "group": conv_out(g)}


@tool
def hyperlink_create(handles: list, text: str, kind: str = "view", link_view: int | None = None) -> bool:
    """Make objects (text, etc.) a hyperlink. kind='view': jump to view number link_view (verified);
    kind='file': text = file path to open (verified); kind='mail': text = mailto address. Links to arbitrary
    drawing objects are rejected by KOMPAS."""
    t = {"view": 2, "object": 2, "file": 1, "mail": 3}[kind]
    target = core.find_view(core.doc2d(), link_view) if kind in ("view", "object") else None
    return bool(_d1().CreateHyperLink(tuple(obj_of(h) for h in handles), t, text, target, 0))


@tool
def table_merge(handle: str, r1: int, c1: int, r2: int, c2: int, divide: bool = False,
                columns: int = 1, rows: int = 1) -> str:
    """Merge the cell range (r1,c1)-(r2,c2) (0-based, inclusive) of a drawing table; divide=True splits it
    instead into columns x rows."""
    obj_of(handle).Update()
    rng = cast(obj_of(handle), "ITable").Range(r1, c1, r2, c2)
    if divide:
        rng.DivideCells(columns, rows, False)
    else:
        rng.CombineCells()
    obj_of(handle).Update()
    return "ok"


@tool
def assoc_table_add(model_path: str, x: float, y: float, report: str = "properties", view: int | None = None) -> dict:
    """x,y are in the coordinates of the target view (view=0 = system view = sheet coordinates).
    Associative table linked to a 3D document (e.g. an assembly): report = properties | embodiments | pattern_variables
    | addition_numbers (ksReportTypeEnum). It rebuilds when the model changes (doc_rebuild)."""
    rt = {"properties": 0, "embodiments": 1, "pattern_variables": 2, "addition_numbers": 3}[report]
    o = sc(view).AssociationTables.Add(model_path, rt)
    o.X, o.Y = x, y
    r = done(o)
    try:
        o.Rebuild()
    except Exception:
        pass
    return r
