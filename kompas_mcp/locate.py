"""Locate the KOMPAS-3D installation (stdlib only: usable by the installer before dependencies are installed).

Resolution order: KOMPAS_BIN env var -> user config (~/.kompas-mcp/config.json) -> COM registration in the registry
-> typical install folders on all fixed drives.  A valid "Bin" folder contains kAPI7.tlb and KOMPAS.exe.
"""
from __future__ import annotations

import glob
import json
import os
import string

CONFIG_DIR = os.path.join(os.path.expanduser("~"), ".kompas-mcp")
CONFIG_PATH = os.path.join(CONFIG_DIR, "config.json")
MARKERS = ("kAPI7.tlb",)


def normalize(path: str | None) -> str | None:
    """Accept the KOMPAS root folder, its Bin folder or KOMPAS.exe; return the valid Bin folder or None."""
    if not path:
        return None
    p = os.path.normpath(path.strip().strip('"'))
    if os.path.isfile(p):
        p = os.path.dirname(p)
    for cand in (p, os.path.join(p, "Bin")):
        if all(os.path.isfile(os.path.join(cand, m)) for m in MARKERS):
            return cand
    return None


def _from_registry() -> list[str]:
    out = []
    try:
        import winreg
        for prog in ("KOMPAS.Application.7", "KOMPAS.Application.5"):
            try:
                with winreg.OpenKey(winreg.HKEY_CLASSES_ROOT, prog + r"\CLSID") as k:
                    clsid = winreg.QueryValue(k, "")
                with winreg.OpenKey(winreg.HKEY_CLASSES_ROOT, rf"CLSID\{clsid}\LocalServer32") as k:
                    cmd = winreg.QueryValue(k, "").strip().strip('"')
                out.append(cmd.split('" ')[0].strip('"'))
            except OSError:
                continue
    except ImportError:
        pass
    return out


def _from_disk() -> list[str]:
    out = []
    drives = [f"{d}:\\" for d in string.ascii_uppercase if os.path.exists(f"{d}:\\")]
    for dr in drives:
        for pf in ("Program Files", "Program Files (x86)"):
            for pat in ("ASCON/KOMPAS-3D*", "ASCON/KOMPAS*", "KOMPAS*", "ASCON*/KOMPAS*"):
                out += glob.glob(os.path.join(dr, pf, pat))
    return out


def saved_config() -> dict:
    try:
        with open(CONFIG_PATH, encoding="utf-8") as f:
            return json.load(f)
    except (OSError, ValueError):
        return {}


def save_config(bin_dir: str) -> str:
    os.makedirs(CONFIG_DIR, exist_ok=True)
    cfg = saved_config()
    cfg["kompas_bin"] = bin_dir
    with open(CONFIG_PATH, "w", encoding="utf-8") as f:
        json.dump(cfg, f, ensure_ascii=False, indent=2)
    return CONFIG_PATH


def find_all() -> list[str]:
    """All valid Bin folders found automatically, best first, without duplicates."""
    cands = [os.environ.get("KOMPAS_BIN"), saved_config().get("kompas_bin")] + _from_registry() + _from_disk()
    seen, res = set(), []
    for c in cands:
        b = normalize(c)
        if b and b.lower() not in seen:
            seen.add(b.lower())
            res.append(b)
    return res


_cached: str | None = None


def kompas_bin() -> str:
    """The Bin folder to use, or a RuntimeError telling how to configure it."""
    global _cached
    if _cached:
        return _cached
    found = find_all()
    if not found:
        raise RuntimeError(
            "KOMPAS-3D installation not found. Run install.bat (python install.py) and give the KOMPAS folder, "
            "or set the KOMPAS_BIN environment variable to the Bin folder (it must contain kAPI7.tlb).")
    _cached = found[0]
    return _cached


if __name__ == "__main__":
    print("\n".join(find_all()) or "not found")
