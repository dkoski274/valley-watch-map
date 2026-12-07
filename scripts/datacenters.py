"""Data centers worldwide from OpenStreetMap -> data/datacenters.json.

There is no official public inventory of data centers, so the map uses OpenStreetMap (telecom=data_center and
building=data_center). Asking the public Overpass servers live from the browser was slow and often failed, so this
job downloads everything once a week instead (one query, long timeout, several mirrors) and the map reads the file.

Runs in GitHub Actions. Data: OpenStreetMap contributors, ODbL.
"""
import json, os, sys, time, urllib.parse, urllib.request, datetime as dt

MIRRORS = ["https://overpass-api.de/api/interpreter", "https://maps.mail.ru/osm/tools/overpass/api/interpreter",
           "https://overpass.private.coffee/api/interpreter", "https://overpass.kumi.systems/api/interpreter"]
OUT = "data/datacenters.json"
KEEP = ["name", "operator", "owner", "addr:housenumber", "addr:street", "addr:city", "addr:state", "addr:country",
        "website", "contact:website", "building:levels", "power_capacity", "plant:output:electricity", "start_date"]


def query(bbox):
    s, w, n, e = bbox
    return f'[out:json][timeout:180];(nwr["telecom"="data_center"]({s},{w},{n},{e});nwr["building"="data_center"]({s},{w},{n},{e}););out center tags;'


def fetch_tile(bbox):
    body = urllib.parse.urlencode({"data": query(bbox)}).encode()
    last = None
    for attempt in range(4):
        for u in MIRRORS:
            try:
                req = urllib.request.Request(u, data=body, headers={"User-Agent": "valley-watch-map/1.0 (github.com/dkoski274/valley-watch-map)"})
                with urllib.request.urlopen(req, timeout=240) as r:
                    j = json.loads(r.read())
                if "elements" in j and not (j.get("remark") or "").lower().startswith("runtime error"):
                    return j["elements"]
                last = f"{u}: {(j.get('remark') or 'no elements')[:150]}"
            except Exception as e:
                last = f"{u}: {e}"
        time.sleep(20 * (attempt + 1))
    raise RuntimeError(str(last))


def fetch():
    """The world in 30-degree tiles, small enough that the public servers answer."""
    out, failed = [], []
    for s in range(-60, 90, 30):
        for w in range(-180, 180, 30):
            bbox = (s, w, s + 30, w + 30)
            try:
                els = fetch_tile(bbox)
                out += els
                print(f"tile {bbox}: {len(els)}")
            except Exception as e:
                failed.append(bbox)
                print(f"tile {bbox} failed: {e}", file=sys.stderr)
            time.sleep(2)
    if failed:
        print(f"{len(failed)} tiles failed", file=sys.stderr)
        if len(failed) > 6:
            sys.exit("too many tiles failed; keeping the previous file")
    return out


def main():
    els = fetch()
    seen, rows = set(), []
    for el in els:
        lat = el.get("lat", (el.get("center") or {}).get("lat"))
        lon = el.get("lon", (el.get("center") or {}).get("lon"))
        if lat is None or lon is None:
            continue
        t = el.get("tags") or {}
        k = (t.get("name", ""), round(lat, 3), round(lon, 3))
        if k in seen:
            continue   # the same site mapped as both a campus and its buildings
        seen.add(k)
        rows.append([round(lat, 5), round(lon, 5), el["type"][0] + str(el["id"]), {x: t[x] for x in KEEP if t.get(x)}])
    if len(rows) < 1000:
        sys.exit(f"only {len(rows)} data centers; keeping the previous file")
    rows.sort(key=lambda r: (r[0], r[1]))
    os.makedirs("data", exist_ok=True)
    json.dump({"updated": dt.datetime.now(dt.timezone.utc).strftime("%Y-%m-%dT%H:%MZ"), "rows": rows}, open(OUT, "w"), separators=(",", ":"))
    print(f"{len(rows)} data centers, {os.path.getsize(OUT) / 1e6:.1f} MB")


if __name__ == "__main__":
    main()
