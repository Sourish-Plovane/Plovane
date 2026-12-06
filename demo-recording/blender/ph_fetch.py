"""Download CC0 assets from Poly Haven (polyhaven.com) into ./ph/: models as glTF, textures as JPG maps, HDRIs.
usage: python ph_fetch.py list            -> ph/models.txt, ph/textures.txt, ph/hdris.txt (slug | name | categories)
       python ph_fetch.py get <slug>...    -> downloads each (kind detected), 2k
"""
import json, os, sys, urllib.request
API = "https://api.polyhaven.com"; OUT = "ph"; os.makedirs(OUT, exist_ok=True)
UA = {"User-Agent": "film-render/1.0"}
def j(u): return json.loads(urllib.request.urlopen(urllib.request.Request(u, headers=UA), timeout=60).read())
def dl(u, p):
    if os.path.exists(p): return
    os.makedirs(os.path.dirname(p), exist_ok=True)
    open(p, "wb").write(urllib.request.urlopen(urllib.request.Request(u, headers=UA), timeout=300).read())
if sys.argv[1] == "list":
    for t in ("models", "textures", "hdris"):
        d = j(f"{API}/assets?t={t}")
        with open(f"{OUT}/{t}.txt", "w") as f:
            for k, v in sorted(d.items()): f.write(f"{k} | {v['name']} | {','.join(v.get('categories', []))} | {','.join(v.get('tags', []))}\n")
        print(t, len(d))
else:
    allm = j(f"{API}/assets")
    res = sys.argv[3] if len(sys.argv) > 3 and sys.argv[2] == "--res" else "2k"
    for slug in [a for a in sys.argv[2:] if not a.startswith("--") and a != res]:
        typ = allm[slug]["type"]; files = j(f"{API}/files/{slug}")        # 0 hdri, 1 texture, 2 model
        if typ == 2 and "gltf" not in files: print("no gltf for", slug, list(files)); continue
        if typ == 0:
            f = files["hdri"][res]["hdr"]; dl(f["url"], f"{OUT}/{slug}.hdr")
        elif typ == 1:
            for m in ("Diffuse", "nor_gl", "Rough", "AO", "Displacement", "arm"):
                if m in files and res in files[m]:
                    f = files[m][res].get("jpg") or files[m][res].get("png"); dl(f["url"], f"{OUT}/{slug}/{m}.{f['url'].rsplit('.', 1)[1]}")
        else:
            g = files["gltf"][res]["gltf"]; dl(g["url"], f"{OUT}/{slug}/{slug}.gltf")
            for rel, f in g.get("include", {}).items(): dl(f["url"], f"{OUT}/{slug}/{rel}")
        print("got", slug, typ, flush=True)
