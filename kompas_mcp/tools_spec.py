"""Specification documents (.spw): rows by section, column texts."""
from __future__ import annotations
from . import core
from .core import cast, conv_out
from .reg import tool

SECTIONS = {"documentation": 5, "complexes": 10, "assembly_units": 15, "parts": 20, "standard_items": 25,
            "other_items": 30, "materials": 35, "kits": 40}
COLS = {"format": 1, "zone": 2, "position": 3, "mark": 4, "name": 5, "count": 6, "note": 7, "mass": 8,
        "material": 9}


def _desc():
    d = core.active_doc()
    if int(d.DocumentType) != 3:
        raise RuntimeError("Active document is not a specification (.spw): create it with doc_new('specification')")
    return d, d.SpecificationDescriptions.Item(0)


def _col(cols, ctype):
    for i in range(cols.Count):
        c = cols.Item(i)
        if int(c.ColumnType) == ctype and int(c.BlockNumber) == 0:
            return c
    return None


@tool
def spec_add_rows(rows: list) -> list:
    """Add rows to the active specification (doc_new('specification')). Each row dict:
    {section: 'parts'|'documentation'|'assembly_units'|'standard_items'|'other_items'|'materials'|'kits'|5..40,
     name, mark (обозначение), count, note, format, zone, position}.
    Sections: documentation=5, complexes=10, assembly_units=15, parts=20, standard_items=25, other_items=30,
    materials=35, kits=40. Position numbers are assigned by KOMPAS."""
    d, desc = _desc()
    out = []
    for i, r in enumerate(rows):
        try:
            sec = r.get("section", "parts")
            sec = SECTIONS[sec] if isinstance(sec, str) else int(sec)
            o = desc.BaseObjects.Add(sec, 0)
            cols = o.Columns
            for key, ctype in COLS.items():
                if key in r:
                    c = _col(cols, ctype)
                    if c is None:
                        raise KeyError(f"column '{key}' is not in this specification style")
                    c.Text.Str = str(r[key])
            o.Update()
            out.append({"i": i, "ok": True})
        except Exception as e:
            out.append({"i": i, "error": core.fmt_err(e)})
    desc.Update()
    return out


@tool
def spec_list() -> list:
    """Read all rows of the active specification: section, and the text of every column."""
    d, desc = _desc()
    bo = desc.BaseObjects
    out = []
    for i in range(bo.Count):
        o = bo.Item(i)
        rec = {"index": i, "section": int(o.Section)}
        cols = o.Columns
        for j in range(cols.Count):
            c = cols.Item(j)
            try:
                t = c.Text.Str if c.Text is not None else ""
            except Exception:
                t = ""
            if t:
                rec[c.ColumnName] = t
        out.append(rec)
    return out
