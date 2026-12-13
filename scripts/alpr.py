"""License plate reader cameras (ALPRs, mostly Flock Safety) from OpenStreetMap -> data/alpr.json.

There is no official public list of these cameras. Volunteers, largely through the DeFlock project (deflock.me),
map them in OpenStreetMap as man_made=surveillance with surveillance:type=ALPR, with the maker, the operating
agency and the direction the camera faces when known. This job downloads them all once a week (in tiles, from
several public Overpass mirrors) and the map reads the file.

Runs in GitHub Actions. Data: OpenStreetMap contributors, ODbL.
"""
import json, os, sys, time, urllib.parse, urllib.request, datetime as dt

MIRRORS = ["https://overpass-api.de/api/interpreter", "https://maps.mail.ru/osm/tools/overpass/api/interpreter",
           "https://overpass.private.coffee/api/interpreter", "https://overpass.kumi.systems/api/interpreter"]
OUT = "data/alpr.json"
UA = "valley-watch-map/1.0 (github.com/dkoski274/valley-watch-map)"


def fetch_tile(bbox):
    s, w, n, e = bbox
    q = f'[out:json][timeout:180];nwr["surveillance:type"="ALPR"]({s},{w},{n},{e});out center tags;'
    body = urllib.parse.urlencode({"data": q}).encode()
    last = None
    for attempt in range(4):
        for u in MIRRORS:
            try:
                with urllib.request.urlopen(urllib.request.Request(u, data=body, headers={"User-Agent": UA}), timeout=240) as r:
                    j = json.loads(r.read())
                if "elements" in j and not (j.get("remark") or "").lower().startswith("runtime error"):
                    return j["elements"]
                last = f"{u}: {(j.get('remark') or 'no elements')[:150]}"
            except Exception as e:
                last = f"{u}: {e}"
        time.sleep(20 * (attempt + 1))
    raise RuntimeError(str(last))


def tiles():
    # the US (where nearly all mapped ALPRs are) in 10-degree tiles, the rest of the world in 30-degree tiles
    for s in range(20, 70, 10):
        for w in range(-170, -60, 10):
            yield (s, w, s + 10, w + 10)
    for s in range(-60, 90, 30):
        for w in range(-180, 180, 30):
            if s in (0, 30) and w in (-180, -150, -120, -90):
                continue   # overlaps the US tiles; duplicates are dropped anyway
            yield (s, w, s + 30, w + 30)


def maker(t):
    m = (t.get("manufacturer") or t.get("brand") or "").strip()
    low = m.lower()
    if "flock" in low: return "Flock Safety"
    if "motorola" in low or "vigilant" in low: return "Motorola Solutions"
    if "genetec" in low: return "Genetec"
    if "leonardo" in low or "elsag" in low: return "Leonardo (ELSAG)"
    if "axon" in low: return "Axon"
    if "rekor" in low: return "Rekor"
    return m[:40]


def main():
    els, failed = [], []
    for bbox in tiles():
        try:
            got = fetch_tile(bbox)
            els += got
            print(f"tile {bbox}: {len(got)}")
        except Exception as e:
            failed.append(bbox)
            print(f"tile {bbox} failed: {e}", file=sys.stderr)
        time.sleep(2)
    if len(failed) > 4:
        sys.exit(f"{len(failed)} tiles failed; keeping the previous file")
    makers, ops, rows, seen = {}, {}, [], set()
    idx = lambda d, k: d.setdefault(k, len(d))
    for el in els:
        key = el["type"][0] + str(el["id"])
        if key in seen:
            continue
        seen.add(key)
        lat = el.get("lat", (el.get("center") or {}).get("lat"))
        lon = el.get("lon", (el.get("center") or {}).get("lon"))
        if lat is None or lon is None:
            continue
        t = el.get("tags") or {}
        d = (t.get("direction") or t.get("camera:direction") or "").strip()[:12]
        op = (t.get("operator") or "").strip()[:80]
        rows.append([round(lat, 5), round(lon, 5), key, idx(makers, maker(t)), idx(ops, op), d,
                     (t.get("camera:mount") or t.get("support") or "")[:20]])
    if len(rows) < 5000:
        sys.exit(f"only {len(rows)} cameras; keeping the previous file")
    rows.sort(key=lambda r: (r[0], r[1]))
    os.makedirs("data", exist_ok=True)
    json.dump({"updated": dt.datetime.now(dt.timezone.utc).strftime("%Y-%m-%dT%H:%MZ"), "makers": list(makers), "operators": list(ops), "rows": rows},
              open(OUT, "w"), separators=(",", ":"))
    flock = sum(1 for r in rows if list(makers)[r[3]] == "Flock Safety")
    print(f"{len(rows)} ALPR cameras ({flock} Flock), {os.path.getsize(OUT) / 1e6:.1f} MB")


if __name__ == "__main__":
    main()
