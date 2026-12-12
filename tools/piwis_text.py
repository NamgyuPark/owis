#!/usr/bin/env python3
"""Extract the official PIWIS English texts of a local PIWIS installation (local tooling, output is not published).

PIWIS does not translate the ODX databases themselves: next to them every platform has a text export
(workspace/vehicle-platform/<platform>/pttd-ka) with
  textid_mapping_dump.dat    ODX object ID + kind (LONGNAME, DESCRIPTION ...) -> text ID   (Java serialized HashMap)
  mapping_<locale>_vtext.dat text ID -> text in that language                              (Java serialized HashMap)

This writes <out>/<PLATFORM>.json = {"oid": {ODX object ID: English long name}, "de": {PIWIS German: English}}
which build_pack.py uses before the machine translation.

Needs javaobj-py3 (pip install javaobj-py3).
Usage: python3 piwis_text.py <PIWIS workspace dir> <out dir> [PLATFORM ...]
"""
import os, sys, json, collections
try:
    import javaobj.v2 as jo
except ImportError:
    sys.exit("needs javaobj-py3: pip install javaobj-py3")

def fields(v):
    out = {}
    for cd, fs in getattr(v, "field_data", {}).items():
        for fd, val in fs.items(): out[fd.name] = val
    return out

def texts(path):
    m = jo.load(open(path, "rb"))
    out = {}
    for k, v in m.items():
        f = fields(v)
        if "text" in f and f["text"] is not None and str(f["text"]).strip(): out[str(k)] = str(f["text"]).strip()
    return out

def extract(ws, plat, locale="en_GB"):
    d = os.path.join(ws, "vehicle-platform", plat.lower(), "pttd-ka")
    en = texts(os.path.join(d, "mapping_%s_vtext.dat" % locale))
    de = texts(os.path.join(d, "mapping_de_DE_vtext.dat"))
    oid = {}
    for k, v in jo.load(open(os.path.join(d, "textid_mapping_dump.dat"), "rb")).items():
        if v is None or not str(v): continue
        f = fields(k)
        if str(f.get("type")).split(": ")[-1].rstrip("]") != "LONGNAME": continue
        t = en.get(str(v))
        if t: oid[str(f["oid"])] = t
    pairs = collections.defaultdict(collections.Counter)
    for k, t in de.items():
        if k in en: pairs[t][en[k]] += 1
    return {"oid": oid, "de": {k: c.most_common(1)[0][0] for k, c in pairs.items()}}

if __name__ == "__main__":
    ws, out = sys.argv[1], sys.argv[2]
    plats = sys.argv[3:] or sorted(os.listdir(os.path.join(ws, "vehicle-platform")))
    os.makedirs(out, exist_ok=True)
    for p in plats:
        if not os.path.isfile(os.path.join(ws, "vehicle-platform", p.lower(), "pttd-ka", "textid_mapping_dump.dat")): continue
        r = extract(ws, p)
        name = {"918s": "918S", "9x1": "9x1", "9x6": "9x6", "9x7": "9x7", "cajun": "Cajun"}.get(p.lower(), p.upper())
        json.dump(r, open(os.path.join(out, name + ".json"), "w", encoding="utf-8"), ensure_ascii=False)
        print("%-6s object names %6d  German->English %6d" % (name, len(r["oid"]), len(r["de"])))
