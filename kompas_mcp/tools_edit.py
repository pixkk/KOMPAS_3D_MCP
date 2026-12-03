"""2D editing: move / rotate / mirror / copy / scale / arrays / fillet / chamfer / offset."""
from __future__ import annotations
import math
from . import core
from .core import cast, conv_out, obj_of
from .reg import tool
from . import tools_2d as t2


def _d5():
    d = core.app5().ActiveDocument2D
    if d is None:
        raise RuntimeError("API5 has no active 2D document")
    return d


def _find_by_ref(ref, view=None):
    """API7 object (as handle dict) that has the given Reference; scans the view's collections."""
    for factory, names in ((core.dc, t2._COLL), (core.sc, t2._SYM)):
        c = factory(view)
        for cn in names:
            try:
                coll = getattr(c, cn)
                for i in range(coll.Count):
                    o = coll.Item(i)
                    if int(o.Reference) == int(ref):
                        return conv_out(t2._best(o, cn))
            except Exception:
                continue
    return None


@tool
def object_transform(handles: list, op: str, dx: float = 0, dy: float = 0, x: float = 0, y: float = 0,
                     angle: float = 0, scale: float = 1.0, x1: float = 0, y1: float = 0, x2: float = 1, y2: float = 0,
                     copy: bool = False, view: int | None = None) -> list:
    """Edit existing objects (handles from draw_2d/objects_list):
      move    {dx,dy}                       rotate {x,y,angle}  (about point x,y, degrees ccw)
      mirror  {x1,y1,x2,y2, copy}           mirror about the line (x1,y1)-(x2,y2); copy=True keeps the original
      copy    {dx,dy, angle=0, scale=1}     copy shifted by dx,dy (about base x,y for angle/scale): returns the copies
      scale   {x,y,scale}                   scale about the point x,y (replaces the object by a scaled copy)
    Returns handles of the resulting objects (new objects for copy/mirror-copy/scale)."""
    d5 = _d5()
    res = []
    for h in handles:
        o = obj_of(h)
        ref = int(o.Reference)
        if op == "move":
            d5.ksMoveObj(ref, dx, dy); res.append(conv_out(o))
        elif op == "rotate":
            d5.ksRotateObj(ref, x, y, angle); res.append(conv_out(o))
        elif op == "mirror":
            new = d5.ksSymmetryObj(ref, x1, y1, x2, y2, "1" if copy else "0")
            res.append(_find_by_ref(new, view) if copy else conv_out(o))
        elif op == "copy":
            new = d5.ksCopyObj(ref, x, y, x + dx, y + dy, scale, angle)
            res.append(_find_by_ref(new, view) or {"reference": int(new)})
        elif op == "scale":
            new = d5.ksCopyObj(ref, x, y, x, y, scale, 0)
            d5.ksDeleteObj(ref)
            res.append(_find_by_ref(new, view) or {"reference": int(new)})
        else:
            raise KeyError(f"unknown op {op}")
    return res


@tool
def array_2d(handles: list, kind: str = "linear", count: int = 3, dx: float = 10, dy: float = 0,
             cx: float = 0, cy: float = 0, angle: float = 30, view: int | None = None) -> list:
    """Make copies of objects. kind='linear': count-1 copies shifted by (dx,dy) each (step); kind='circular': count-1
    copies rotated by 'angle' degrees each about the centre (cx,cy). Returns all new objects."""
    d5 = _d5()
    out = []
    for h in handles:
        ref = int(obj_of(h).Reference)
        for i in range(1, count):
            if kind == "linear":
                new = d5.ksCopyObj(ref, 0, 0, dx * i, dy * i, 1, 0)
            else:
                new = d5.ksCopyObj(ref, cx, cy, cx, cy, 1, angle * i)
            out.append(_find_by_ref(new, view) or {"reference": int(new)})
    return out


def _line_pts(o):
    return (o.X1, o.Y1), (o.X2, o.Y2)


def _intersect(p1, p2, p3, p4):
    x1, y1 = p1; x2, y2 = p2; x3, y3 = p3; x4, y4 = p4
    den = (x1 - x2) * (y3 - y4) - (y1 - y2) * (x3 - x4)
    if abs(den) < 1e-12:
        raise RuntimeError("lines are parallel")
    a = x1 * y2 - y1 * x2; b = x3 * y4 - y3 * x4
    return ((a * (x3 - x4) - (x1 - x2) * b) / den, (a * (y3 - y4) - (y1 - y2) * b) / den)


def _corner(h1, h2):
    """Intersection point P and, for each line, which end is near P (index 1/2) plus unit vector from P to the far end."""
    l1, l2 = obj_of(h1), obj_of(h2)
    a1, a2 = _line_pts(l1)
    b1, b2 = _line_pts(l2)
    P = _intersect(a1, a2, b1, b2)
    info = []
    for l, (q1, q2) in ((l1, (a1, a2)), (l2, (b1, b2))):
        d1 = math.dist(P, q1); d2 = math.dist(P, q2)
        near, far = (1, q2) if d1 <= d2 else (2, q1)
        L = math.dist(P, far)
        info.append((l, near, ((far[0] - P[0]) / L, (far[1] - P[1]) / L), L))
    return P, info


def _set_end(l, which, pt):
    if which == 1:
        l.X1, l.Y1 = pt
    else:
        l.X2, l.Y2 = pt
    l.Update()


@tool
def fillet_2d(line1: str, line2: str, radius: float, view: int | None = None) -> dict:
    """Round the corner between two line segments with an arc of the given radius: both lines are trimmed to the
    tangent points and an arc is added."""
    P, ((l1, n1, u1, L1), (l2, n2, u2, L2)) = _corner(line1, line2)
    cosv = max(-1.0, min(1.0, u1[0] * u2[0] + u1[1] * u2[1]))
    th = math.acos(cosv)  # angle between the two rays from P
    if th < 1e-6 or abs(th - math.pi) < 1e-6:
        raise RuntimeError("lines are collinear")
    d = radius / math.tan(th / 2)
    if d > min(L1, L2):
        raise RuntimeError(f"radius too large: tangent length {d:.2f} exceeds the shorter line ({min(L1, L2):.2f})")
    T1 = (P[0] + u1[0] * d, P[1] + u1[1] * d)
    T2 = (P[0] + u2[0] * d, P[1] + u2[1] * d)
    bis = (u1[0] + u2[0], u1[1] + u2[1]); bl = math.hypot(*bis)
    cd = radius / math.sin(th / 2)
    C = (P[0] + bis[0] / bl * cd, P[1] + bis[1] / bl * cd)
    a1 = math.degrees(math.atan2(T1[1] - C[1], T1[0] - C[0])) % 360
    a2 = math.degrees(math.atan2(T2[1] - C[1], T2[0] - C[0])) % 360
    if (a2 - a1) % 360 > 180:  # keep the short arc, counter-clockwise from start to end
        a1, a2 = a2, a1
    _set_end(l1, n1, T1); _set_end(l2, n2, T2)
    arc = core.dc(view).Arcs.Add()
    arc.Xc, arc.Yc, arc.Radius, arc.Direction, arc.Angle1, arc.Angle2 = C[0], C[1], radius, False, a1, a2  # ccw
    return {"arc": t2.done(arc), "tangent_points": [T1, T2], "centre": C}


@tool
def chamfer_2d(line1: str, line2: str, distance: float, distance2: float | None = None,
               view: int | None = None) -> dict:
    """Chamfer the corner between two line segments: both lines are trimmed (distance from the corner on the first,
    distance2 or the same on the second) and a connecting segment is added."""
    P, ((l1, n1, u1, L1), (l2, n2, u2, L2)) = _corner(line1, line2)
    d2 = distance if distance2 is None else distance2
    if distance > L1 or d2 > L2:
        raise RuntimeError("chamfer distance exceeds the line length")
    T1 = (P[0] + u1[0] * distance, P[1] + u1[1] * distance)
    T2 = (P[0] + u2[0] * d2, P[1] + u2[1] * d2)
    _set_end(l1, n1, T1); _set_end(l2, n2, T2)
    seg = core.dc(view).LineSegments.Add()
    seg.X1, seg.Y1, seg.X2, seg.Y2 = T1[0], T1[1], T2[0], T2[1]
    return {"segment": t2.done(seg)}


@tool
def offset_2d(handle: str, distance: float, side: str = "left", view: int | None = None) -> dict:
    """Equidistant (offset) curve of an object at the given distance. side: 'left'|'right' relative to the curve
    direction (for closed contours left = inside for ccw contours)."""
    e = core.dc(view).Equidistants.Add()
    e.BaseObject = obj_of(handle)
    e.Side = side == "left"
    e.LeftRadius = distance
    e.RightRadius = distance
    return t2.done(e)


@tool
def trim_2d(handle: str, x1: float, y1: float, x2: float, y2: float, x3: float | None = None, y3: float | None = None,
            delete_old: bool = True, view: int | None = None) -> dict:
    """Trim a curve keeping only the part between the points (x1,y1) -> (x2,y2) (points on the curve). For closed
    curves (circle, ellipse) give a third point (x3,y3) lying on the part to keep. Returns the resulting object."""
    d5 = _d5()
    ref = int(obj_of(handle).Reference)
    new = d5.ksTrimmCurve(ref, x1, y1, x2, y2, x3 if x3 is not None else (x1 + x2) / 2,
                          y3 if y3 is not None else (y1 + y2) / 2, delete_old)
    if not new:
        raise RuntimeError("KOMPAS could not trim the curve (check that the points lie on it)")
    return _find_by_ref(new, view) or {"reference": int(new)}


@tool
def extend_line(handle: str, end: int = 2, to: float | None = None, by: float | None = None) -> dict:
    """Extend a line segment: end = 1 or 2 (which end moves), either by 'by' mm along its direction or to total
    length 'to'."""
    o = obj_of(handle)
    ux, uy = (o.X2 - o.X1) / o.Length, (o.Y2 - o.Y1) / o.Length
    add = by if by is not None else (to - o.Length)
    if end == 2:
        o.X2, o.Y2 = o.X2 + ux * add, o.Y2 + uy * add
    else:
        o.X1, o.Y1 = o.X1 - ux * add, o.Y1 - uy * add
    return t2.done(o)
