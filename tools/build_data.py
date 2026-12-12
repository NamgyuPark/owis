#!/usr/bin/env python3
"""Build the vehicle data packs from YOUR OWN installation of the manufacturer's diagnostic software.

OpenDiag ships no vehicle data. This builds it, in English, from the diagnostic database of an installation
you own and are licensed to use. It works offline: the English texts come from the translation cache that
ships with OpenDiag (tools/i18n/), so no translation model is needed.

Usage:
    python3 build_data.py <Projects-V folder> [<MIG Projects-V folder>] [--out <dir>] [--lang de] [ID ...]

  <Projects-V folder>  the folder of your installation that holds the per-line sub-folders (G1, 992, J1 ...),
                       e.g. ...\\PIDT\\Projects-V . For the older lines (996/986, 997/987, Cayenne 955) pass the
                       MIG folder too, e.g. ...\\PIDT_MIG\\Projects-V .
  --out <dir>          where to write the packs (default: ./data, read by the app next to the exe).
  --lang de            keep the original texts instead of English (local use only, never share such a pack).
  ID ...               build only these lines (e.g. G1 992); default: every line found.
"""
import os, sys
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import build_pack, platforms, json
HERE = os.path.dirname(os.path.abspath(__file__))

def line_dir(roots, p):
    """the line's folder: <Projects-V>/G1, and for the older lines <PIDT_MIG/Projects-V>/9x7 (MIG/9x7 in a merged copy)"""
    for r in roots:
        for d in (p["dir"], os.path.basename(p["dir"])):
            if os.path.isdir(os.path.join(r, d)) and any(f.endswith(".bv.db") for f in os.listdir(os.path.join(r, d))):
                return r, os.path.join(r, d)
    return None, None

def official_english(roots, only):
    """The English names the installation itself shows: every install, German ones too, has an English text export
    next to Projects-V (Pidt/workspace/vehicle-platform/<line>/pttd-ka). Read once and kept in .piwis_en/ (local,
    never shared). Needs javaobj-py3; without it the built-in translation is used."""
    try:
        import piwis_text
    except SystemExit:
        print("  Tip: for the exact English names of your installation, run once:  python -m pip install javaobj-py3")
        print("  (continuing with the built-in translation)\n")
        return None
    cache = os.path.join(HERE, "..", ".piwis_en"); os.makedirs(cache, exist_ok=True); n = 0
    for p in platforms.PLATFORMS:
        if only and p["id"] not in only: continue
        r, _ = line_dir(roots, p)
        if not r: continue
        ws = os.path.normpath(os.path.join(r, "..", "Pidt", "workspace"))
        name = os.path.basename(p["dir"]).lower()
        d = os.path.join(ws, "vehicle-platform", name, "pttd-ka")
        src = os.path.join(d, "textid_mapping_dump.dat")
        if not (os.path.isfile(src) and os.path.isfile(os.path.join(d, "mapping_en_GB_vtext.dat"))): continue
        f = os.path.join(cache, p["id"] + ".json")
        if not (os.path.isfile(f) and os.path.getmtime(f) >= os.path.getmtime(src)):
            print("  reading the official English names of", p["id"], "...", flush=True)
            try:
                json.dump(piwis_text.extract(ws, name), open(f, "w", encoding="utf-8"), ensure_ascii=False)
            except Exception as e:
                print("   (could not read them: %s - built-in translation for this line)" % e); continue
        n += 1
    return os.path.abspath(cache) if n else None

def main():
    args = [a for a in sys.argv[1:] if not a.startswith("--") and a.strip()]   # the .bat passes "" without MIG
    lang = "de" if "--lang" in sys.argv and "de" in sys.argv[sys.argv.index("--lang") + 1:sys.argv.index("--lang") + 2] else "en"
    out = sys.argv[sys.argv.index("--out") + 1] if "--out" in sys.argv else os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "data")
    roots = [a for a in args if os.path.isdir(a)]
    only = {a for a in args if not os.path.isdir(a)}
    if not roots:
        print(__doc__); print("ERROR: give the path to your installation's Projects-V folder."); return 2
    os.makedirs(out, exist_ok=True); built = 0
    en_dir = official_english(roots, only) if lang != "de" else None
    if en_dir: os.environ["OWIS_PIWIS_EN"] = en_dir
    for p in platforms.PLATFORMS:
        if only and p["id"] not in only: continue
        _, proj = line_dir(roots, p)
        if not proj: continue
        print("==", p["id"], p["title"], flush=True)
        pack, missing = build_pack.build(proj, p["id"], p["title"], lang)
        if en_dir and os.path.isfile(os.path.join(en_dir, p["id"] + ".json")):
            # the guided-job rules match the German names; with the official English two German names can share one
            # English text, so resolve the jobs on a German build of the same data
            dp, _ = build_pack.build(proj, p["id"], p["title"], "de", progress=lambda *a: None)
            if not build_pack.take_jobs(pack, dp): print("   warning: guided jobs resolved on the English names")
        suffix = "_de" if lang == "de" else ""
        path = os.path.join(out, p["id"] + suffix + ".json")
        json.dump(pack, open(path, "w", encoding="utf-8"), ensure_ascii=False, separators=(",", ":"))
        print("   -> %s  (%d control units, %d functions, %.1f MB, %d texts not translated)" % (
            os.path.abspath(path), len(pack["mods"]), sum(len(m["svc"]) for m in pack["mods"]),
            os.path.getsize(path) / 1e6, len(missing)))
        built += 1
    print("\nBuilt %d vehicle line(s). Desktop: put the 'data' folder next to OWIS. Android (owis-android): copy the folder to the phone and tap Import data folder." % built)
    if not built: print("No vehicle lines found under", roots, "- is this the Projects-V folder?")
    return 0

if __name__ == "__main__":
    sys.exit(main())
