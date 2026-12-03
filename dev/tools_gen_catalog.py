"""Generate api_catalog.json from KOMPAS type libraries."""
import json, os, sys, pythoncom
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from kompas_mcp.locate import kompas_bin
BIN = kompas_bin()
LIBS = ["kAPI7", "kAPI5", "kAPI2D5COM", "kAPI3D5COM", "ksConstants", "ksConstants3D"]
KIND = {0: "enum", 1: "record", 2: "module", 3: "interface", 4: "dispatch", 5: "coclass", 6: "alias", 7: "union"}
VT = {2:"short",3:"long",4:"float",5:"double",6:"currency",7:"date",8:"string",9:"object",11:"bool",12:"variant",13:"unknown",16:"i1",17:"u1",18:"u2",19:"u4",20:"i8",21:"u8",22:"int",23:"uint",24:"void",25:"hresult",26:"ptr",27:"safearray",28:"carray",29:"userdefined",30:"lpstr",31:"lpwstr"}

def tname(ti, td):
    if isinstance(td, int):
        return VT.get(td & 0xFFF, str(td))
    vt = td[0]
    if vt in (26, 27):
        inner = td[1]
        if isinstance(inner, tuple):
            return ("ptr " if vt == 26 else "array ") + tname(ti, inner)
    if vt == 29:
        try:
            return ti.GetRefTypeInfo(td[1]).GetDocumentation(-1)[0]
        except Exception:
            return "userdefined"
    return VT.get(vt & 0xFFF, str(vt))

out = {}
for lib in LIBS:
    tl = pythoncom.LoadTypeLib(os.path.join(BIN, lib + ".tlb"))
    items = {}
    for i in range(tl.GetTypeInfoCount()):
        ti = tl.GetTypeInfo(i); a = ti.GetTypeAttr()
        name, doc = tl.GetDocumentation(i)[:2]
        k = KIND.get(a[5], str(a[5]))
        e = {"kind": k, "doc": doc or ""}
        if k == "enum":
            e["values"] = {}
            for v in range(a[7]):
                vd = ti.GetVarDesc(v)
                e["values"][ti.GetNames(vd[0])[0]] = vd[1]
        elif k in ("interface", "dispatch"):
            ms = []
            for f in range(a[6]):
                fd = ti.GetFuncDesc(f)
                names = ti.GetNames(fd[0])
                inv = fd[4]  # 1 func, 2 get, 4 put, 8 putref
                params = []
                for j, p in enumerate(fd[2]):
                    params.append(f"{names[j+1] if j+1 < len(names) else 'p'+str(j)}:{tname(ti, p[0])}")
                ms.append([names[0], {1: "call", 2: "get", 4: "put", 8: "putref"}.get(inv, str(inv)),
                           tname(ti, fd[8][0] if isinstance(fd[8], tuple) and isinstance(fd[8][0], tuple) else fd[8]), params])
            e["members"] = ms
        elif k == "coclass":
            e["implements"] = []
            for t in range(a[8]):
                try:
                    e["implements"].append(ti.GetRefTypeInfo(ti.GetRefTypeOfImplType(t)).GetDocumentation(-1)[0])
                except Exception: pass
        items[name] = e
    out[lib] = items
    print(lib, len(items), file=sys.stderr)
with open(os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "kompas_mcp", "api_catalog.json"), "w", encoding="utf-8") as f:
    json.dump(out, f, ensure_ascii=False, separators=(",", ":"))
