"""Data centers worldwide from OpenStreetMap -> data/datacenters.json.

There is no official public inventory of data centers, so the map uses OpenStreetMap (telecom=data_center and
building=data_center). Asking the public Overpass servers live from the browser was slow and often failed, so this
job downloads everything once a week instead (one query, long timeout, several mirrors) and the map reads the file.

Runs in GitHub Actions. Data: OpenStreetMap contributors, ODbL.
"""
import json, os, sys, time, urllib.parse, urllib.request, datetime as dt

MIRRORS = ["https://overpass-api.de/api/interpreter", "https://overpass.private.coffee/api/interpreter",
           "https://overpass.kumi.systems/api/interpreter", "https://maps.mail.ru/osm/tools/overpass/api/interpreter"]
QUERY = '[out:json][timeout:900];(nwr["telecom"="data_center"];nwr["building"="data_center"];);out center tags;'
OUT = "data/datacenters.json"
KEEP = ["name", "operator", "owner", "addr:housenumber", "addr:street", "addr:city", "addr:state", "addr:country",
        "website", "contact:website", "building:levels", "power_capacity", "plant:output:electricity", "start_date"]


def fetch():
    body = urllib.parse.urlencode({"data": QUERY}).encode()
    last = None
    for attempt in range(2):
        for u in MIRRORS:
            try:
                req = urllib.request.Request(u, data=body, headers={"User-Agent": "valley-watch-map/1.0 (github.com/dkoski274/valley-watch-map)"})
                with urllib.request.urlopen(req, timeout=960) as r:
                    j = json.loads(r.read())
                if j.get("elements"):
                    print(f"{u}: {len(j['elements'])} elements")
                    return j["elements"]
                last = f"{u}: empty ({j.get('remark', '')[:200]})"
            except Exception as e:
                last = f"{u}: {e}"
            print(last, file=sys.stderr)
        time.sleep(60)
    sys.exit("all Overpass servers failed; keeping the previous file. " + str(last))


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
